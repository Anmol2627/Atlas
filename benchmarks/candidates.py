"""Freeze the Phase 5 validation pool, independent of reranking and test data."""

import json
from pathlib import Path
from time import perf_counter

from qdrant_client import QdrantClient
from run import dataset

from codeatlas.chunking.strategies import CodeChunker, expand
from codeatlas.embeddings import Encoder
from codeatlas.embeddings.providers import Provider
from codeatlas.retrieval.engines import Dense, Hybrid, Lexical
from codeatlas.retrieval.optimized import open_store


def main() -> None:
    docs, questions = dataset("validation")
    model = Provider("mini")
    assert isinstance(model.backend, Encoder)
    splitter = CodeChunker("ast", model.backend.tokenizer)
    chunks = []
    for source in docs.values():
        for child in splitter.split(source):
            if "parent_start_byte" in child.metadata:
                parent = expand(child, source)
                if len(parent.page_content.encode()) <= 16384:
                    child.metadata["context"] = parent.page_content
            chunks.append(child)
    db = QdrantClient(":memory:")
    try:
        store = open_store(db, model)
        store.add_documents(chunks, ids=[f"{i:032x}" for i in range(len(chunks))])
        retrieve = Hybrid(Dense(store), Lexical(chunks), 50, 50)
        rows = []
        for question, path, pos in questions:
            start = perf_counter()
            found = retrieve.search(question, 50)
            elapsed = (perf_counter() - start) * 1000
            if len(found) != 50:
                raise ValueError("incomplete candidate pool")
            rows.append(
                dict(
                    query=question,
                    path=path,
                    byte=pos,
                    retrieval_ms=elapsed,
                    hits=[h.model_dump(mode="json") for h in found],
                )
            )
        print(len(rows), "validation questions", len(chunks), "children")
        Path("data/phase5-validation.json").write_text(
            json.dumps(rows), encoding="utf8"
        )
    finally:
        db.close()


if __name__ == "__main__":
    main()
