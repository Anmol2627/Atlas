from math import log2


def ranking_metrics(ranking: list[str], relevant: set[str], k: int) -> dict[str, float]:
    """Binary relevance. A duplicate consumes a slot but never earns credit twice."""
    if not relevant or k < 1:
        raise ValueError("expected nonempty labels and positive k")
    seen = set()
    ranks = []
    for rank, key in enumerate(ranking[:k], 1):
        if key in relevant and key not in seen:
            ranks.append(rank)
            seen.add(key)
    ideal = sum(1 / log2(i + 1) for i in range(1, min(k, len(relevant)) + 1))
    return {
        "recall": len(ranks) / len(relevant),
        "precision": len(ranks) / k,
        "mrr": 1 / ranks[0] if ranks else 0.0,
        "ndcg": sum(1 / log2(i + 1) for i in ranks) / ideal,
    }
