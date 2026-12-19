"""One isolated run per invocation. No cache, one query per inference."""

import argparse
import hashlib
import json
import os
from math import ceil
from pathlib import Path
from statistics import mean, median
from time import perf_counter

import psutil
from langchain_core.documents import Document
from qdrant_client import QdrantClient
from transformers import AutoTokenizer

from atlas.chunking.strategies import CodeChunker, expand
from atlas.embeddings import MODEL, REVISION
from atlas.embeddings.providers import SPECS, Provider
from atlas.ingestion.models import LanguageName
from atlas.ingestion.parser import parse
from atlas.retrieval.optimized import hits, open_store


def dataset(split: str) -> tuple[dict[str, Document], list[tuple[str, str, int]]]:
    source = json.loads(Path(f"data/{split}.json").read_text(encoding="utf8"))
    docs = {}
    labels: dict[str, list[tuple[str, int]]] = {}
    for path, text in sorted(source["files"].items()):
        lang: LanguageName = "python" if path.endswith(".py") else "typescript"
        raw = text.encode()
        docs[path] = Document(
            page_content=text,
            metadata={
                "path": path,
                "language": lang,
                "repository": source["repository"],
                "commit": source["commit"],
                "sha256": hashlib.sha256(raw).hexdigest(),
            },
        )
        symbols, error = parse(raw, lang)
        if error:
            raise ValueError(path)
        for s in symbols:
            if s.kind == "function":
                offset = raw.index(s.name.encode(), s.start_byte, s.end_byte)
                labels.setdefault(s.name, []).append((path, offset))
    queries = []
    for row in Path(f"benchmarks/{split}.txt").read_text(encoding="utf8").splitlines():
        label, q = row.split("|")
        matches = labels.get(label, [])
        if len(matches) != 1:
            raise ValueError((label, matches))
        path, pos = matches[0]
        queries.append((q, path, pos))
    return docs, queries


def run(split: str, strategy: str, name: str) -> None:
    docs, queries = dataset(split)
    tokenizer = AutoTokenizer.from_pretrained(MODEL, revision=REVISION)
    chunker = CodeChunker(strategy, tokenizer)
    chunks = [c for doc in docs.values() for c in chunker.split(doc)]
    model = Provider(name)
    model.embed_query("warmup")
    db = QdrantClient(":memory:")
    store = open_store(db, model)
    start = perf_counter()
    vectors = model.embed_documents([c.page_content for c in chunks])
    elapsed = perf_counter() - start
    from qdrant_client.models import PointStruct

    db.upsert(
        store.collection_name,
        points=[
            PointStruct(
                id=i,
                vector=v,
                payload={"page_content": c.page_content, "metadata": c.metadata},
            )
            for i, (c, v) in enumerate(zip(chunks, vectors, strict=True))
        ],
    )
    from typing import Any

    results: list[dict[str, Any]] = []
    times = []
    for q, path, pos in queries:
        start = perf_counter()
        ranked = hits(store, q, 5)
        contexts = [expand(c, docs[c.metadata["path"]]) for c, _ in ranked]
        times.append((perf_counter() - start) * 1000)
        rank = next(
            (
                i
                for i, (c, _) in enumerate(ranked, 1)
                if c.metadata["path"] == path
                and c.metadata["start_byte"] <= pos < c.metadata["end_byte"]
            ),
            0,
        )
        results.append(
            dict(
                query=q,
                path=path,
                byte=pos,
                rank=rank,
                latency_ms=times[-1],
                context_bytes=sum(len(c.page_content.encode()) for c in contexts),
            )
        )
    mem = psutil.Process().memory_info()
    db.close()
    summary = dict(
        split=split,
        model=name,
        strategy=strategy,
        revision=SPECS[name].revision,
        commit=next(iter(docs.values())).metadata["commit"],
        chunks=len(chunks),
        queries=len(queries),
        batch=4,
        size=192,
        overlap_fixed=32,
        embedding_seconds=elapsed,
        chunks_per_second=len(chunks) / elapsed,
        median_ms=median(times),
        p95_ms=sorted(times)[ceil(0.95 * len(times)) - 1],
        peak_mib=getattr(mem, "peak_wset", mem.rss) / 1048576,
        hit1=mean(r["rank"] == 1 for r in results),
        hit5=mean(r["rank"] > 0 for r in results),
        mrr5=mean(1 / r["rank"] if r["rank"] else 0 for r in results),
    )
    print(summary)
    root = Path(os.getenv("ATLAS_RESULTS", "benchmarks/results"))
    root.mkdir(exist_ok=True)
    (root / f"{split}-{strategy}-{name}.json").write_text(
        json.dumps({"summary": summary, "results": results}, indent=2), encoding="utf8"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("strategy", choices=["fixed", "recursive", "ast"])
    parser.add_argument("model", choices=list(SPECS))
    parser.add_argument("--split", default="validation", choices=["validation", "test"])
    args = parser.parse_args()
    run(args.split, args.strategy, args.model)
