import os
from itertools import batched
from pathlib import Path
from uuid import uuid4

from langchain_qdrant import QdrantVectorStore
from qdrant_client import QdrantClient, models

from codeatlas.chunking import Chunk, SourceSplitter
from codeatlas.embeddings import REVISION, Encoder
from codeatlas.ingestion import SourceLoader


def connect() -> QdrantClient:
    mode = os.getenv("QDRANT_MODE", "local")
    if mode == "local":
        return QdrantClient(path=os.getenv("QDRANT_PATH", "data/qdrant"))
    if mode == "server":
        return QdrantClient(url=os.getenv("QDRANT_URL", "http://127.0.0.1:6333"))
    raise ValueError("Unknown QDRANT_MODE")


def store(db: QdrantClient, encoder: Encoder, name: str) -> QdrantVectorStore:
    # The collection is created below with the pinned 384-dimensional model.
    # Avoid an extra model invocation for dimension validation on each search.
    return QdrantVectorStore(
        client=db,
        collection_name=name,
        embedding=encoder,
        validate_collection_config=False,
    )


def index(
    db: QdrantClient, encoder: Encoder, root: Path, size: int = 192, overlap: int = 32
) -> str:
    name = f"atlas_{REVISION[:8]}_lc_{size}_{overlap}_{uuid4().hex}"
    splitter = SourceSplitter(encoder.tokenizer, size, overlap)
    chunks = splitter.iter_documents(SourceLoader(root).lazy_load())
    vector_store = None
    for batch in batched(chunks, 32):
        if vector_store is None:
            db.create_collection(
                name,
                vectors_config=models.VectorParams(
                    size=384, distance=models.Distance.COSINE
                ),
            )
            vector_store = store(db, encoder, name)
        vector_store.add_documents(list(batch), wait=True)
    if vector_store is None:
        raise ValueError("No indexable source found")
    return name


def search(
    db: QdrantClient, encoder: Encoder, name: str, question: str, k: int
) -> list[tuple[Chunk, float]]:
    if (
        k < 1
        or not question.strip()
        or not name.startswith(f"atlas_{REVISION[:8]}_")
        or not name.replace("_", "").isalnum()
    ):
        raise ValueError("Check collection, question and positive K")
    if name.startswith(f"atlas_{REVISION[:8]}_lc_"):
        results = store(db, encoder, name).similarity_search_with_score(
            question, k=k, search_params=models.SearchParams(exact=True)
        )
        return [
            (
                Chunk(
                    doc.metadata["path"],
                    doc.metadata["start"],
                    doc.metadata["end"],
                    doc.page_content,
                ),
                score,
            )
            for doc, score in results
        ]
    # Original 0.1 collections have flat payloads.
    hits = db.query_points(
        name,
        query=encoder.embed_query(question),
        limit=k,
        search_params=models.SearchParams(exact=True),
    ).points
    return [(Chunk(**(hit.payload or {})), hit.score) for hit in hits]
