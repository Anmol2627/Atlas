"""Pure source snapshot. Never check out or execute benchmark code."""

import json
import os
import subprocess
from pathlib import Path
from time import perf_counter

from neo4j import GraphDatabase
from qdrant_client import QdrantClient

from codeatlas.chunking.strategies import CodeChunker
from codeatlas.embeddings import Encoder
from codeatlas.embeddings.providers import Provider
from codeatlas.graph.build import build
from codeatlas.graph.store import Store
from codeatlas.ingestion.models import Report, Repository
from codeatlas.ingestion.pipeline import SnapshotLoader
from codeatlas.ingestion.snapshot import Entries
from codeatlas.retrieval.adaptive import Adaptive, GraphRetriever, Plan, route
from codeatlas.retrieval.engines import Dense, Filters, Hybrid, Lexical
from codeatlas.retrieval.optimized import open_store

SHA = "c76ad293a7f19933e49d21697549e15160acc1b9"


def read(*args: str) -> bytes:
    return subprocess.check_output(["git", "--no-replace-objects", *args], timeout=30)


def main() -> None:
    repo = Repository(identity="benchmark:codeatlas-src", commit=SHA, branch=None)
    files = (
        read("ls-tree", "-r", "--name-only", SHA, "src/codeatlas").decode().splitlines()
    )
    entries: Entries = {
        p: read("cat-file", "blob", SHA + ":" + p) for p in files if p.endswith(".py")
    }
    docs = list(SnapshotLoader(entries, Report(repository=repo)).lazy_load())
    for d in docs:
        d.metadata.update(repository=repo.identity, commit=repo.commit)
    filters = Filters(repository=repo.identity, commit=repo.commit)
    db = QdrantClient(":memory:")
    provider = Provider("mini", batch=16)
    assert isinstance(provider.backend, Encoder)
    tokenizer = provider.backend.tokenizer
    dense = {}
    counts = {}
    for strategy in ("fixed", "ast"):
        splitter = CodeChunker(strategy, tokenizer)
        chunks = [c for d in docs for c in splitter.split(d)]
        store = open_store(db, provider)
        store.add_documents(chunks, ids=[f"{n:032x}" for n in range(len(chunks))])
        counts[strategy] = len(chunks)
        dense[strategy] = Dense(store)
    hybrid = Hybrid(dense["ast"], Lexical(chunks))
    results = []
    with GraphDatabase.driver(
        os.environ["ATLAS_TEST_NEO4J_URI"],
        auth=("neo4j", os.environ["ATLAS_TEST_NEO4J_PASSWORD"]),
    ) as driver:
        graph = Store(driver, repo)
        graph.save(build(repo, entries))
        adaptive = Adaptive(
            hybrid, chunks, filters, GraphRetriever(graph, chunks, filters)
        )
        hybrid.search("warmup", 20, filters)
        graph.query("callers", "parse", depth=2, limit=20)
        for line in Path("benchmarks/adaptive.txt").read_text().splitlines():
            group, q, labels = line.split("|")
            gold = ["src/codeatlas/" + p for p in labels.split()]
            assert set(gold) <= set(entries)
            row: dict[str, object] = {"group": group, "question": q, "gold": gold}
            plan = route(q)
            for arm in ("naive", "hybrid", "graph", "adaptive"):
                start = perf_counter()
                if arm == "naive":
                    hits = dense["fixed"].search(q, 20, filters)
                elif arm == "hybrid":
                    hits = hybrid.search(q, 20, filters)
                else:
                    hits, error = adaptive.retrieve(
                        Plan(q, plan.modes, (q,)) if arm == "graph" else plan, 20
                    )
                    if error:
                        raise RuntimeError(error)
                ms = 1000 * (perf_counter() - start)
                row[arm] = dict(ms=ms, hits=[h.model_dump(mode="json") for h in hits])
            results.append(row)
    db.close()
    Path("data/phase7.json").write_text(
        json.dumps(dict(commit=SHA, counts=counts, files=len(docs), rows=results)),
        encoding="utf8",
    )
    print(counts, len(results))


if __name__ == "__main__":
    main()
