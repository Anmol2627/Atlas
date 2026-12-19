"""Source-aware ranking of LangChain documents with per-channel evidence."""

import re
from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence
from math import log1p
from typing import Literal, Protocol

from langchain_core.documents import Document
from langchain_qdrant import QdrantVectorStore
from pydantic import BaseModel, ConfigDict
from qdrant_client import QdrantClient, models


class Filters(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    repository: str | None = None
    commit: str | None = None
    language: str | None = None
    path: str | None = None

    def allows(self, d: Document) -> bool:
        return all(
            d.metadata.get(k) == v
            for k, v in self.model_dump(exclude_none=True).items()
        )

    def qdrant(self) -> models.Filter | None:
        values = self.model_dump(exclude_none=True)
        return (
            models.Filter(
                must=[
                    models.FieldCondition(
                        key="metadata." + k, match=models.MatchValue(value=v)
                    )
                    for k, v in values.items()
                ]
            )
            if values
            else None
        )


ALL = Filters()


class Contribution(BaseModel):
    rank: int
    score: float
    credit: float = 0.0


class SearchResult(BaseModel):
    document: Document
    score: float
    trace: dict[str, Contribution]

    @property
    def key(self) -> tuple[str, ...]:
        m = self.document.metadata
        if "start_byte" not in m:
            return (str(m.get("_id", self.document.page_content)),)
        return tuple(
            str(m[k])
            for k in ("repository", "commit", "path", "start_byte", "end_byte")
        )


class Retriever(Protocol):
    def search(
        self, query: str, k: int, filters: Filters = ALL
    ) -> list[SearchResult]: ...


def ranked(
    pairs: Iterable[tuple[Document, float]], channel: str, k: int, filters: Filters
) -> list[SearchResult]:
    out: list[SearchResult] = []
    seen = set()
    for doc, score in pairs:
        if not filters.allows(doc):
            continue
        result = SearchResult(
            document=doc,
            score=score,
            trace={channel: Contribution(rank=len(out) + 1, score=score)},
        )
        if result.key not in seen:
            out.append(result)
            seen.add(result.key)
        if len(out) >= k:
            break
    return out


class Dense:
    def __init__(self, store: QdrantVectorStore, exact: bool = True, ef: int = 128):
        if ef < 1:
            raise ValueError("positive ef required")
        self.store = store
        self.params = models.SearchParams(exact=exact, hnsw_ef=ef)

    def search(self, query: str, k: int, filters: Filters = ALL) -> list[SearchResult]:
        if k < 1 or not query.strip():
            return []
        pairs = self.store.similarity_search_with_score(
            query, k=k, filter=filters.qdrant(), search_params=self.params
        )
        return ranked(pairs, "dense", k, filters)


def tokens(text: str) -> list[str]:
    terms = []
    for word in re.findall(r"[\w$]+", text):
        pieces = re.sub(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", " ", word)
        parts = pieces.replace("_", " ").replace("$", " ").casefold().split()
        if not parts:
            continue
        terms.append(word.casefold())
        if parts != [word.casefold()]:
            terms.extend(parts)
            terms.append("=" + word)
    return terms


def scroll(db: QdrantClient, name: str, filters: Filters) -> Iterable[Document]:
    offset = None
    while True:
        points, offset = db.scroll(
            name,
            scroll_filter=filters.qdrant(),
            limit=256,
            offset=offset,
            with_payload=True,
            with_vectors=False,
        )
        for p in points:
            data = p.payload or {}
            yield Document(page_content=data["page_content"], metadata=data["metadata"])
        if offset is None:
            return


class Lexical:
    def __init__(
        self, documents: Iterable[Document], mode: Literal["bm25", "symbol"] = "bm25"
    ):
        self.mode = mode
        self.docs = list(documents)
        self.postings: dict[str, dict[int, int]] = defaultdict(dict)
        self.lengths: list[int] = []
        for i, d in enumerate(self.docs):
            terms = (
                (d.metadata.get("bm25_terms") or tokens(d.page_content))
                if mode == "bm25"
                else d.metadata.get("definitions", [])
            )
            self.lengths.append(len(terms))
            for term, count in Counter(terms).items():
                self.postings[term][i] = count

    def search(self, query: str, k: int, filters: Filters = ALL) -> list[SearchResult]:
        if not query.strip() or k < 1:
            return []
        allowed = {i for i, d in enumerate(self.docs) if filters.allows(d)}
        n = len(allowed)
        if not n:
            return []
        avg = sum(self.lengths[i] for i in allowed) / n or 1
        scores: dict[int, float] = defaultdict(float)
        terms = [query.strip()] if self.mode == "symbol" else tokens(query)
        for term in dict.fromkeys(terms):
            posting = self.postings.get(term, {})
            ids = allowed.intersection(posting)
            idf = log1p((n - len(ids) + 0.5) / (len(ids) + 0.5))
            for i in ids:
                tf = posting[i]
                scores[i] += (
                    1.0
                    if self.mode == "symbol"
                    else idf
                    * tf
                    * 2.2
                    / (tf + 1.2 * (0.25 + 0.75 * self.lengths[i] / avg))
                )

        def order(i: int) -> tuple[float, str, str, str, int]:
            m = self.docs[i].metadata
            return -scores[i], m["repository"], m["commit"], m["path"], m["start_byte"]

        return ranked(
            ((self.docs[i], scores[i]) for i in sorted(scores, key=order)),
            self.mode,
            k,
            filters,
        )


def fuse(
    lists: dict[str, Sequence[SearchResult]],
    k: int,
    constant: int = 60,
    filters: Filters = ALL,
) -> list[SearchResult]:
    if constant < 0:
        raise ValueError("negative RRF constant")
    combined: dict[tuple[str, ...], SearchResult] = {}
    for channel, items in lists.items():
        seen = set()
        for item in items:
            if item.key in seen or not filters.allows(item.document):
                continue
            seen.add(item.key)
            rank = len(seen)
            credit = 1 / (constant + rank)
            hit = combined.setdefault(
                item.key, SearchResult(document=item.document, score=0, trace={})
            )
            hit.trace[channel] = Contribution(
                rank=rank, score=item.score, credit=credit
            )
            hit.score += credit
    return sorted(combined.values(), key=lambda h: (-h.score, h.key))[: max(0, k)]


class Hybrid:
    def __init__(
        self,
        dense: Retriever,
        sparse: Retriever,
        dense_k: int = 30,
        sparse_k: int = 30,
        constant: int = 60,
    ):
        if min(dense_k, sparse_k, constant) < 0:
            raise ValueError("negative retrieval setting")
        self.dense, self.sparse = dense, sparse
        self.dense_k, self.sparse_k, self.constant = dense_k, sparse_k, constant

    def search(self, query: str, k: int, filters: Filters = ALL) -> list[SearchResult]:
        if not query.strip() or k < 1:
            return []
        return fuse(
            {
                "dense": self.dense.search(query, self.dense_k, filters),
                "bm25": self.sparse.search(query, self.sparse_k, filters),
            },
            k,
            self.constant,
            filters,
        )
