import argparse
import json
import os
from pathlib import Path
from uuid import uuid4

from langchain_core.documents import Document
from langchain_qdrant import QdrantVectorStore
from qdrant_client import QdrantClient, models

from codeatlas.chunking.strategies import CodeChunker, expand
from codeatlas.embeddings.providers import Provider
from codeatlas.ingestion.models import Report
from codeatlas.ingestion.pipeline import SnapshotLoader
from codeatlas.ingestion.snapshot import snapshot
from codeatlas.retrieval import connect
from codeatlas.retrieval.engines import Dense


def configured() -> Provider:
    return Provider(
        os.getenv("ATLAS_MODEL", "mini"),
        int(os.getenv("ATLAS_BATCH", "4")),
        Path("data/embeddings.sqlite"),
    )


def open_store(
    db: QdrantClient,
    model: Provider,
    name: str | None = None,
    *,
    benchmark_hnsw: bool = False,
) -> QdrantVectorStore:
    # Leave room for nested Qdrant segment paths on Windows.
    prefix = f"p4_{model.namespace[:24]}_"
    if name is None:
        name = prefix + uuid4().hex[:16]
        db.create_collection(
            name,
            hnsw_config=models.HnswConfigDiff(
                m=16,
                ef_construct=100,
                full_scan_threshold=10 if benchmark_hnsw else 10000,
            ),
            optimizers_config=models.OptimizersConfigDiff(
                indexing_threshold=10, default_segment_number=1
            )
            if benchmark_hnsw
            else None,
            vectors_config=models.VectorParams(
                size=model.spec.dimension, distance=models.Distance.COSINE
            ),
        )
    elif (
        not name.startswith((prefix, f"p3_{model.namespace}_"))
        or not name.replace("_", "").isalnum()
    ):
        raise ValueError("incompatible collection")
    return QdrantVectorStore(
        client=db,
        embedding=model,
        collection_name=name,
        validate_collection_config=False,
    )


def hits(
    store: QdrantVectorStore, question: str, k: int
) -> list[tuple[Document, float]]:
    return [(r.document, r.score) for r in Dense(store).search(question, k)]


def build(db: QdrantClient, provider: Provider, source: str, strategy: str) -> str:
    from transformers import AutoTokenizer

    from codeatlas.embeddings import MODEL, REVISION

    repo, entries = snapshot(source)
    loader = SnapshotLoader(entries, Report(repository=repo))
    tokenizer = AutoTokenizer.from_pretrained(MODEL, revision=REVISION)
    chunker = CodeChunker(strategy, tokenizer)
    store = None
    for doc in loader.lazy_load():
        doc.metadata.update(
            repository=repo.identity, commit=repo.commit, branch=repo.branch
        )
        parts = chunker.split(doc)
        if not parts:
            continue
        if store is None:
            store = open_store(db, provider)
        for child in parts:
            if "parent_start_byte" in child.metadata:
                parent = expand(child, doc)
                if len(parent.page_content.encode()) <= 16384:
                    child.metadata["context"] = parent.page_content
                else:
                    child.metadata["oversized_parent"] = True
        store.add_documents(parts, wait=True)
    if store is None:
        raise ValueError("no supported source")
    return store.collection_name


def execute(args: argparse.Namespace) -> None:
    model = configured()
    db = connect()
    try:
        if args.cmd == "build":
            print(build(db, model, args.source, os.getenv("ATLAS_STRATEGY", "ast")))
        else:
            if not args.question.strip() or args.k < 1:
                raise ValueError("expected a question and a positive result count")
            store = open_store(db, model, args.collection)
            for child, score in hits(store, args.question, args.k):
                meta = child.metadata.copy()
                context = meta.pop("context", None)
                if context is not None:
                    meta.update(
                        start=meta["parent_start"],
                        end=meta["parent_end"],
                        start_byte=meta["parent_start_byte"],
                        end_byte=meta["parent_end_byte"],
                    )
                print(
                    json.dumps(
                        dict(
                            score=score,
                            metadata=meta,
                            text=context or child.page_content,
                        )
                    )
                )
    finally:
        db.close()
