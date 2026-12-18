from pathlib import Path
from typing import Any

import pytest
from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings
from qdrant_client import QdrantClient

from codeatlas.chunking.strategies import CodeChunker, expand
from codeatlas.embeddings.providers import SPECS, Provider
from codeatlas.retrieval.optimized import hits, open_store


def tokens(text: str, **kwargs: Any) -> dict[str, Any]:
    return {
        "input_ids": list(range(len(text))),
        "offset_mapping": [(i, i + 1) for i in range(len(text))],
    }


@pytest.mark.parametrize("mode", ["fixed", "recursive", "ast"])
def test_split(mode: str) -> None:
    src = (
        "class Outer:\n    class Inner:\n        def café(self):\n"
        + "            x=3\n" * 16
        + "            return x\n"
    )
    doc = Document(
        page_content=src,
        metadata={
            "path": "app.py",
            "language": "python",
            "commit": "abc",
            "repository": "app",
        },
    )
    parts = CodeChunker(mode, tokens, 48, 8).split(doc)
    assert len(parts) > 3
    for c in parts:
        m = c.metadata
        assert c.page_content == src.encode()[m["start_byte"] : m["end_byte"]].decode()
        assert len(c.page_content) <= 48
        assert m["commit"] == "abc" and m["repository"] == "app"
        assert m["start"] == 1 + src.encode()[: m["start_byte"]].count(b"\n")
    if mode == "ast":
        match = next(c for c in parts if "return x" in c.page_content)
        assert match.metadata["symbol"] == "Outer.Inner.café"
        assert expand(match, doc).page_content.startswith("def café")
        with pytest.raises(ValueError):
            expand(match, Document(page_content=""))
    assert CodeChunker(mode, tokens, 10, 1).split(
        Document(page_content="unknown code", metadata={"path": "x.xyz"})
    )


class Fake(Embeddings):
    def __init__(self) -> None:
        self.calls: list[list[str]] = []

    def embed_query(self, text: str) -> list[float]:
        return self.embed_documents([text])[0]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        self.calls.append(texts)
        return [[1.0] + [0.0] * 767 for _ in texts]


def test_cache_and_isolation(tmp_path: Path) -> None:
    fake = Fake()
    db = QdrantClient(":memory:")
    try:
        model = Provider("code", 2, tmp_path / "db.sqlite", fake)
        model.embed_documents(["a", "a", "b", "c"])
        model.embed_documents(["a"])
        model.embed_query("a")
        assert fake.calls == [["a", "b"], ["c"], [SPECS["code"].prefix + "a"]]
        assert model.hits == 1
        reopened = Provider("code", 2, tmp_path / "db.sqlite", Fake())
        assert reopened.embed_query("a") == [1.0] + [0.0] * 767
        assert reopened.hits == 1
        store = open_store(db, model)
        store.add_documents([Document(page_content="a")])
        assert hits(store, "a", 1)[0][0].page_content == "a"
        with pytest.raises(ValueError):
            open_store(db, Provider("mini", backend=fake), store.collection_name)
    finally:
        db.close()


def test_snapshot_build() -> None:
    from unittest.mock import patch

    from codeatlas.ingestion.models import Repository
    from codeatlas.retrieval.optimized import build

    repo = Repository(identity="fixture", branch="main", commit="a" * 40)
    entries = {"x.py": b"def total():\n    return 42\n"}
    db = QdrantClient(":memory:")
    model = Provider("code", backend=Fake())
    try:
        with (
            patch(
                "codeatlas.retrieval.optimized.snapshot", return_value=(repo, entries)
            ),
            patch("transformers.AutoTokenizer.from_pretrained", return_value=tokens),
        ):
            name = build(db, model, "fixture", "ast")
        child, _ = hits(open_store(db, model, name), "total", 1)[0]
        assert child.metadata["commit"] == repo.commit
        assert child.metadata["symbol"] == "total"
        assert child.metadata["context"] == "def total():\n    return 42"
    finally:
        db.close()
