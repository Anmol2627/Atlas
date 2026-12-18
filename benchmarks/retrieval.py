"""Compare the same 100 questions and AST children. Run directly from project root."""

import json
import os
import time
from math import ceil
from pathlib import Path
from statistics import mean, median
from typing import Any

from qdrant_client import QdrantClient
from run import dataset

from codeatlas.chunking.strategies import CodeChunker
from codeatlas.embeddings import Encoder
from codeatlas.embeddings.providers import Provider
from codeatlas.evaluation.ranking import ranking_metrics
from codeatlas.retrieval.engines import (
    Dense,
    Filters,
    Hybrid,
    Lexical,
    Retriever,
    scroll,
)
from codeatlas.retrieval.optimized import open_store


def measure(
    split: str, db: QdrantClient, model: Provider, chunker: CodeChunker, ann: bool
) -> dict[str, Any]:
    docs, queries = dataset(split)
    chunks = [chunk for doc in docs.values() for chunk in chunker.split(doc)]
    store = open_store(db, model, benchmark_hnsw=ann)
    store.add_documents(chunks, wait=True)
    name = store.collection_name
    info = db.get_collection(name)
    if ann:
        for _ in range(60):
            if info.indexed_vectors_count == len(chunks) and info.status == "green":
                break
            time.sleep(1)
            info = db.get_collection(name)
        if not info.indexed_vectors_count:
            raise RuntimeError(f"No HNSW index built for {name}")
    print(split, len(chunks), info.indexed_vectors_count, flush=True)
    started = time.perf_counter()
    bm = Lexical(scroll(db, name, Filters()))
    rebuild = time.perf_counter() - started
    dense = Dense(store, exact=not ann)
    methods: dict[str, Retriever] = {
        "dense": dense,
        "bm25": bm,
        "hybrid": Hybrid(dense, bm),
    }
    if ann:
        methods["exact"] = Dense(store)
    rows: list[dict[str, Any]] = []
    for method in methods.values():
        method.search("warm up", 10)
    for j, (query, path, pos) in enumerate(queries):
        order = list(methods)
        results: dict[str, Any] = {}
        for label in order[j % len(order) :] + order[: j % len(order)]:
            start = time.perf_counter()
            found = methods[label].search(query, 10)
            latency = (time.perf_counter() - start) * 1000
            ranking = [
                "target"
                if h.document.metadata["path"] == path
                and h.document.metadata["start_byte"]
                <= pos
                < h.document.metadata["end_byte"]
                else str(i)
                for i, h in enumerate(found)
            ]
            m = ranking_metrics(ranking, {"target"}, 10)
            results[label] = dict(
                rank=ranking.index("target") + 1 if "target" in ranking else 0,
                ms=latency,
                recall5=float("target" in ranking[:5]),
                recall10=m["recall"],
                precision10=m["precision"],
                mrr10=m["mrr"],
                ndcg10=m["ndcg"],
                top=[
                    [h.document.metadata["path"], h.document.metadata["start_byte"]]
                    for h in found
                ],
                ids=[h.key for h in found],
            )
        if ann:
            results["dense"]["ann_recall10"] = (
                len(set(results["dense"]["ids"]) & set(results["exact"]["ids"])) / 10
            )
        for result in results.values():
            del result["ids"]
        rows.append(dict(query=query, path=path, byte=pos, results=results))
    summary = {}
    for label in methods:
        scores = [row["results"][label] for row in rows]
        times = sorted(r["ms"] for r in scores)
        summary[label] = {
            **{
                key: mean(r[key] for r in scores)
                for key in scores[0]
                if key not in ("top", "ms", "rank")
            },
            "median_ms": median(times),
            "p95_ms": times[ceil(0.95 * len(times)) - 1],
        }
    print(summary, flush=True)
    return dict(
        summary=summary,
        queries=rows,
        commit=next(iter(docs.values())).metadata["commit"],
        points=len(chunks),
        indexed=info.indexed_vectors_count,
        rebuild_ms=rebuild * 1000,
    )


def main() -> None:
    url = os.getenv("QDRANT_URL")
    db = QdrantClient(url=url) if url else QdrantClient(":memory:")
    model = Provider("mini")
    assert isinstance(model.backend, Encoder)
    chunker = CodeChunker("ast", model.backend.tokenizer)
    try:
        for split in ["validation", "test"]:
            data = measure(split, db, model, chunker, bool(url))
            root = Path("benchmarks/results")
            root.mkdir(exist_ok=True)
            suffix = "hnsw" if url else "local"
            (root / f"retrieval-{split}-{suffix}.json").write_text(
                json.dumps(data, indent=2), encoding="utf8"
            )
    finally:
        db.close()


if __name__ == "__main__":
    main()
