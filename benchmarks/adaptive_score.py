"""Score four retrieval arms plus the adaptive routing and rewrite variant."""

import json
from pathlib import Path
from statistics import mean, median
from time import perf_counter
from typing import Any

import torch

from codeatlas.evaluation.ranking import ranking_metrics
from codeatlas.retrieval.engines import SearchResult
from codeatlas.retrieval.rerank import BGE, REVISION, rank


def main() -> None:
    data = json.loads(Path("data/phase7.json").read_text(encoding="utf8"))
    rows = data.pop("rows")
    model = BGE()
    model.score(
        "warmup",
        [
            SearchResult.model_validate(h).document
            for h in rows[0]["hybrid"]["hits"][:4]
        ],
    )
    arms = ("naive", "hybrid", "reranked", "graph", "adaptive")
    for row in rows:
        candidates = [SearchResult.model_validate(h) for h in row["hybrid"]["hits"]]
        start = perf_counter()
        ranked = rank(row["question"], candidates, model)
        elapsed = 1000 * (perf_counter() - start)
        if ranked.fallback:
            raise RuntimeError(ranked.fallback)
        row["reranked"] = dict(
            ms=row["hybrid"]["ms"] + elapsed,
            hits=[r.hit.model_dump() for r in ranked.items],
        )
        for arm in arms:
            result = row[arm]
            hits = result.pop("hits")
            paths = [h["document"]["metadata"]["path"] for h in hits[:5]]
            m = ranking_metrics(paths, set(row["gold"]), 5)
            result.update(
                paths=paths,
                recall5=m["recall"],
                mrr5=m["mrr"],
                ndcg5=m["ndcg"],
                complete5=int(m["recall"] == 1),
                graph_hits=sum("graph" in h["trace"] for h in hits[:5]),
            )
    summary: dict[str, Any] = {}
    for group in ("all", "structural", "ordinary"):
        summary[group] = {}
        for arm in arms:
            items = [r[arm] for r in rows if group == "all" or r["group"] == group]
            summary[group][arm] = {
                k: mean(item[k] for item in items)
                for k in ("recall5", "mrr5", "ndcg5", "complete5")
            }
            summary[group][arm]["median_ms"] = median(item["ms"] for item in items)
    print(summary["all"])
    data.update(
        device=torch.cuda.get_device_name() if model.device == "cuda" else "cpu",
        reranker=REVISION,
        summary=summary,
        rows=rows,
    )
    Path("benchmarks/results/adaptive.json").write_text(
        json.dumps(data, indent=2) + "\n", encoding="utf8"
    )


if __name__ == "__main__":
    main()
