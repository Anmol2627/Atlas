"""Matched local end-to-end rebuilds. Generated source is never executed."""

import json
import os
import subprocess
from contextlib import closing
from pathlib import Path
from time import perf_counter
from typing import Any
from uuid import uuid4

import numpy as np
from neo4j import GraphDatabase
from pgserver.postgres_server import get_server
from qdrant_client import QdrantClient

from atlas.chunking.strategies import CodeChunker
from atlas.embeddings import Encoder
from atlas.embeddings.providers import Provider
from atlas.graph.build import digest
from atlas.sync.index import Index, identity


def git(root: Path, *args: str) -> None:
    subprocess.run(
        [
            "git",
            "-C",
            str(root),
            "-c",
            "core.hooksPath=" + os.devnull,
            "-c",
            "user.name=Fixture",
            "-c",
            "user.email=fixture@example.invalid",
            "-c",
            "commit.gpgsign=false",
            "-c",
            "core.autocrlf=false",
            *args,
        ],
        check=True,
        capture_output=True,
    )


def edit(root: Path, count: int, revision: int) -> None:
    for n in range(count):
        previous = (n - 1) % 100
        (root / f"unit{n}.py").write_bytes(
            (
                f"from unit{previous} import cost{previous}\n\ndef cost{n}(quantity):\n    return quantity * {revision * 100 + n + 1}\n\ndef subtotal{n}(quantity):\n    return cost{previous}(quantity) + cost{n}(quantity)\n"
            ).encode()
        )
    git(root, "add", ".")
    git(root, "commit", "-m", f"controlled revision {revision}")


def read(index: Index, key: str, report: dict[str, Any]) -> tuple[Any, ...]:
    points, next_id = index.vectors.scroll(
        report["collection"], limit=1000, with_vectors=True
    )
    assert next_id is None and len(points) == report["chunks"]
    with index.driver.session(database="neo4j") as session:
        graph = session.run(
            """MATCH (a:Atlas {scope:$s}) OPTIONAL MATCH (a)-[r]->(b)
            RETURN properties(a),type(r),r.inferred,b.uid ORDER BY a.uid,type(r),b.uid""",
            s=digest(key, report["commit"]),
        ).values()
    assert graph
    return [p.payload for p in points], graph, np.array([p.vector for p in points])


def main() -> None:
    work = Path("data") / ("incremental-" + uuid4().hex)
    root = work / "repo"
    root.mkdir(parents=True)
    git(root, "init")
    edit(root, 100, 0)
    source = str(root)
    key = identity(source)
    provider = Provider("mini", batch=16)
    assert isinstance(provider.backend, Encoder)
    chunker = CodeChunker("ast", provider.backend.tokenizer)
    results = []
    with (
        get_server(work.resolve() / "postgres") as server,
        closing(QdrantClient(path=str(work / "vectors"))) as db,
        GraphDatabase.driver(
            os.environ["ATLAS_TEST_NEO4J_URI"],
            auth=("neo4j", os.environ["ATLAS_TEST_NEO4J_PASSWORD"]),
        ) as driver,
    ):
        index = Index(server.get_uri(), db, driver)
        print("warmup", index.sync(source, provider, chunker)["chunks"], flush=True)
        for revision, count in enumerate((1, 5, 10), 1):
            edit(root, count, revision)
            start = perf_counter()
            inc = index.sync(source, provider, chunker)
            elapsed = perf_counter() - start
            partial = read(index, key, inc)
            start = perf_counter()
            full = index.sync(source, provider, chunker, full=True)
            baseline = perf_counter() - start
            fresh = read(index, key, full)
            assert full["commit"] == inc["commit"] and partial[:2] == fresh[:2]
            assert inc["parsed"] == count and len(inc["changes"]) == count
            np.testing.assert_allclose(partial[2], fresh[2], atol=1e-5, rtol=1e-5)
            row = dict(
                changed_pct=count,
                full_s=baseline,
                incremental_s=elapsed,
                speedup=baseline / elapsed,
                parsed=inc["parsed"],
                embedded=inc["embedded"],
                reused=inc["reused"],
                chunks=inc["chunks"],
                reuse_fraction=inc["reused"] / inc["chunks"],
                max_vector_delta=float(np.abs(partial[2] - fresh[2]).max()),
                equivalent=True,
            )
            print(row, flush=True)
            results.append(row)
        index.delete(source, lambda _: None)
    (Path(os.getenv("ATLAS_RESULTS", "benchmarks/results")) / "incremental.json").write_text(
        json.dumps(results, indent=2) + "\n", encoding="utf8"
    )


if __name__ == "__main__":
    main()
