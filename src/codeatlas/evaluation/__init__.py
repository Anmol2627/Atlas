import json
from pathlib import Path
from statistics import mean

from qdrant_client import QdrantClient

from codeatlas.embeddings import Encoder
from codeatlas.retrieval import index, search


def metrics(ranking: list[str], relevant: set[str], k: int) -> dict[str, float]:
    if k < 1 or not relevant:
        raise ValueError("Need positive K and relevance judgments")
    top = ranking[:k]
    matches = relevant.intersection(top)
    first = next((1 / r for r, path in enumerate(top, 1) if path in relevant), 0.0)
    return {
        "recall": len(matches) / len(relevant),
        "hit_rate": float(bool(matches)),
        "mrr": first,
    }


def benchmark() -> None:
    base = Path("benchmarks")
    queries = json.loads((base / "queries.json").read_text(encoding="utf8"))
    db = QdrantClient(":memory:")
    encoder = Encoder()
    try:
        name = index(db, encoder, base / "corpus", 192, 32)
        results = []
        for question, expected in queries:
            ranking = [
                chunk.path for chunk, _ in search(db, encoder, name, question, 5)
            ]
            results.append((ranking, set(expected)))
            print(question, ranking)
        for k in [1, 3, 5]:
            scores = [metrics(paths, labels, k) for paths, labels in results]
            print(k, {key: round(mean(s[key] for s in scores), 6) for key in scores[0]})
    finally:
        db.close()
