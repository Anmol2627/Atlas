from collections.abc import Iterator

import pytest
from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings
from langchain_qdrant import QdrantVectorStore
from qdrant_client import QdrantClient, models

from codeatlas.retrieval.engines import (
    Dense,
    Filters,
    Hybrid,
    Lexical,
    fuse,
    ranked,
    scroll,
    tokens,
)


def doc(path: str, repo: str = "one") -> Document:
    return Document(
        page_content="def getHTTP_response(): pass",
        metadata=dict(
            repository=repo,
            commit="abc",
            path=path,
            language="python",
            start_byte=0,
            end_byte=28,
            definitions=["getHTTP_response"],
        ),
    )


class Constant(Embeddings):
    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [[1.0, 0.0] for _ in texts]

    def embed_query(self, text: str) -> list[float]:
        return [1.0, 0.0]


@pytest.fixture
def store() -> Iterator[QdrantVectorStore]:
    db = QdrantClient(":memory:")
    try:
        db.create_collection(
            "test",
            vectors_config=models.VectorParams(size=2, distance=models.Distance.COSINE),
        )
        v = QdrantVectorStore(client=db, collection_name="test", embedding=Constant())
        v.add_documents([doc("a.py"), doc("b.py", "two")])
        yield v
    finally:
        db.close()


def test_filter(store: QdrantVectorStore) -> None:
    sparse = Lexical(scroll(store.client, "test", Filters()))
    dense = Dense(store)
    for r in (dense, sparse, Hybrid(dense, sparse), Lexical(sparse.docs, "symbol")):
        assert r.search(" ", 3) == []
        for mismatch in (
            Filters(repository="absent"),
            Filters(commit="zzz"),
            Filters(path="no"),
            Filters(language="js"),
        ):
            assert not r.search("getHTTP_response", 2, mismatch)
        found = r.search(
            "getHTTP_response",
            1,
            Filters(repository="two", path="b.py", language="python", commit="abc"),
        )
        assert [h.document.metadata["repository"] for h in found] == ["two"]
    assert not Lexical(sparse.docs, "symbol").search("gethttp_response", 2)
    assert not sparse.search("nothing", 2)
    assert len(Hybrid(dense, sparse, 1, 0).search("nothing", 10)) == 1


def test_identifiers() -> None:
    ts = tokens("getHTTPResponse foo_bar x42")
    assert {
        "get",
        "http",
        "response",
        "=getHTTPResponse",
        "foo_bar",
        "foo",
        "bar",
        "x42",
    } <= set(ts)
    other = doc("other")
    other.page_content = "get HTTP response"
    assert (
        Lexical([other, doc("exact")])
        .search("getHTTP_response", 1)[0]
        .document.metadata["path"]
        == "exact"
    )


def test_fusion() -> None:
    a, b, c = doc("a"), doc("b"), doc("c")
    left = ranked([(a, 5), (b, 3)], "dense", 2, Filters())
    right = ranked([(c, 100), (b, 20)], "bm25", 2, Filters())
    result = fuse({"dense": [left[0], *left], "bm25": right}, 3)
    assert len(result) == 3 and result[0].document == b
    assert result[0].score == pytest.approx(2 / 62)
    assert result[0].trace["dense"].rank == 2
    assert result[0].trace["bm25"].score == 20
    assert result[1].score == pytest.approx(1 / 61)
    assert fuse({}, 5) == []
    assert len(fuse({"dense": left, "bm25": []}, 5)) == 2
    assert not fuse({"dense": left}, 3, filters=Filters(repository="two"))


def test_metrics_with_duplicates() -> None:
    from math import log2

    from codeatlas.evaluation.ranking import ranking_metrics

    m = ranking_metrics(["miss", "a", "a", "b"], {"a", "b"}, 3)
    assert m["precision"] == pytest.approx(1 / 3)
    assert m["recall"] == m["mrr"] == 0.5
    assert m["ndcg"] == pytest.approx((1 / log2(3)) / (1 + 1 / log2(3)))
    assert ranking_metrics([], {"a"}, 10)["ndcg"] == 0
