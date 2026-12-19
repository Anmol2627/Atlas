import os
from pathlib import Path
from typing import Any

import pytest
from langchain_core.embeddings import Embeddings

from codeatlas.chunking.strategies import CodeChunker
from codeatlas.embeddings.providers import Provider
from codeatlas.ingestion.models import Repository
from codeatlas.ingestion.snapshot import Entries
from codeatlas.sync.plan import Manifest, prepare


def tokenizer(text: str, **kwargs: Any) -> dict[str, Any]:
    return {
        "input_ids": list(range(len(text))),
        "offset_mapping": [(n, n + 1) for n in range(len(text))],
    }


class Fake(Embeddings):
    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [[1.0] + [0.0] * 383 for _ in texts]

    def embed_query(self, text: str) -> list[float]:
        return self.embed_documents([text])[0]


def test_relink_and_cache() -> None:
    repo = Repository(identity="r", commit="a" * 40, branch="main")
    provider = Provider("mini", backend=Fake())
    splitter = CodeChunker("ast", tokenizer)
    files: Entries = {
        "a.py": b"def f(): pass",
        "b.py": b"from a import f\ndef g(): f()",
        "c.py": b"def h(): pass",
    }
    old = prepare(repo, files, provider, splitter)
    assert any(e.kind == "CALLS" for e in old.graph.edges)
    new = repo.model_copy(update={"commit": "b" * 40})
    files["a.py"] = b"def z(): pass"
    files["d.py"] = files.pop("c.py")
    cached = Manifest.model_validate_json(old.manifest.model_dump_json())
    updated = prepare(new, files, provider, splitter, cached)
    fresh = prepare(new, files, provider, splitter)
    assert updated.graph == fresh.graph and updated.documents == fresh.documents
    assert updated.parsed == updated.embedded == 1
    assert not any(e.kind == "CALLS" for e in updated.graph.edges)
    assert ["R", "c.py", "d.py"] in updated.changes
    assert all(d.metadata["commit"] == new.commit for d in updated.documents)
    assert (
        prepare(new, files, provider, CodeChunker("fixed", tokenizer), cached).reused
        == 0
    )
    provider.namespace = "other"
    assert prepare(new, files, provider, splitter, cached).reused == 0


@pytest.mark.skipif(
    not os.getenv("ATLAS_TEST_NEO4J_URI"), reason="requires isolated Neo4j"
)
def test_live_recovery(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import subprocess
    from contextlib import closing

    from neo4j import GraphDatabase
    from pgserver.postgres_server import get_server
    from qdrant_client import QdrantClient

    from codeatlas.retrieval.engines import Dense, Filters, Lexical, scroll
    from codeatlas.retrieval.optimized import open_store
    from codeatlas.sync.index import Index, identity, published

    provider = Provider("mini", backend=Fake())
    splitter = CodeChunker("ast", tokenizer)
    root = tmp_path / "repo"
    root.mkdir()

    def git(*args: str) -> None:
        subprocess.run(
            [
                "git",
                "-C",
                str(root),
                "-c",
                "core.hooksPath=" + os.devnull,
                "-c",
                "commit.gpgsign=false",
                "-c",
                "user.name=Test",
                "-c",
                "user.email=test@example.invalid",
                *args,
            ],
            check=True,
            capture_output=True,
        )

    git("init")
    (root / "old.py").write_bytes(b"def obsolete(): pass")
    (root / "a.py").write_bytes(b"def compute(): pass")
    (root / "b.py").write_bytes(b"def change(): pass")
    git("add", ".")
    git("commit", "-m", "fixture")
    source = str(root)
    key = identity(source)
    with (
        get_server(tmp_path / "db") as server,
        closing(QdrantClient(":memory:")) as db,
        GraphDatabase.driver(
            os.environ["ATLAS_TEST_NEO4J_URI"],
            auth=("neo4j", os.environ["ATLAS_TEST_NEO4J_PASSWORD"]),
        ) as driver,
    ):
        dsn = server.get_uri()
        index = Index(dsn, db, driver)
        try:
            first = index.sync(source, provider, splitter)
            git("mv", "a.py", "new.py")
            git("rm", "old.py")
            (root / "b.py").write_bytes(b"def updated(): pass")
            (root / "more.py").write_bytes(b"def added(): pass")
            git("add", ".")
            git("commit", "-m", "fixture two")

            def crash(stage: str) -> None:
                if stage == "publish":
                    raise RuntimeError("simulated termination")

            with pytest.raises(RuntimeError, match="simulated"):
                index.sync(source, provider, splitter, progress=crash)
            with published(dsn, key) as (sha, name):
                assert (sha, name) == (first["commit"], first["collection"])
            result = index.sync(source, provider, splitter)
            assert result["changes"] == [
                ["A", "more.py"],
                ["D", "old.py"],
                ["M", "b.py"],
                ["R", "a.py", "new.py"],
            ]
            assert result["reused"] == 1
            assert index.sync(source, provider, splitter)["status"] == "unchanged"
            import argparse

            from codeatlas.retrieval import adaptive_command

            observed = []
            monkeypatch.setenv("ATLAS_SYNC_REPOSITORY", key)
            monkeypatch.setenv("CODEATLAS_DATABASE_URL", dsn)
            monkeypatch.setattr(
                adaptive_command,
                "search",
                lambda args, identity, commit: observed.append(
                    (args.collection, identity, commit)
                ),
            )
            adaptive_command.run(argparse.Namespace(collection="current"))
            assert observed == [(result["collection"], key, result["commit"])]
            assert (
                index.sync(source, provider, splitter, job_id="revoked")["status"]
                == "revoked"
            )
            with published(dsn, key) as (sha, name):
                scope = Filters(repository=key, commit=sha)
                docs = list(scroll(db, name, scope))
                assert {d.metadata["path"] for d in docs} == {
                    "new.py",
                    "more.py",
                    "b.py",
                }
                assert not Lexical(docs).search("obsolete", 3, scope)
                assert (
                    len(
                        Dense(open_store(db, provider, name)).search(
                            "obsolete", 5, scope
                        )
                    )
                    == 3
                )
                assert len(db.get_collections().collections) == 1
        finally:
            index.delete(source, lambda _: None)
        assert not db.get_collections().collections
        with driver.session(database="neo4j") as session:
            assert not session.run(
                "MATCH (n:Atlas {repository:$r}) RETURN n", r=key
            ).data()
        with pytest.raises(ValueError, match="no published"):
            with published(dsn, key):
                pass
