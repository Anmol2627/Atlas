"""Measure two nested candidate pools with one scoring pass per validation query."""

import json
from collections.abc import Sequence
from pathlib import Path
from statistics import mean, median, quantiles
from time import perf_counter
from typing import Any

import tiktoken
import torch
from langchain_core.documents import Document

from codeatlas.evaluation.ranking import ranking_metrics
from codeatlas.retrieval.context import Evidence, assemble
from codeatlas.retrieval.engines import SearchResult
from codeatlas.retrieval.rerank import BGE, REVISION, rank


class Timed:
    def __init__(self, model: BGE):
        self.model = model
        self.ms = {0: 0.0}

    def score(self, query: str, documents: Sequence[Document]) -> list[float]:
        start = perf_counter()
        values = self.model.score(query, documents[:20])
        self.ms[20] = (perf_counter() - start) * 1000
        values.extend(self.model.score(query, documents[20:]))
        self.ms[50] = (perf_counter() - start) * 1000
        return values


def verify(evidence: Evidence, snapshot: dict[str, Any]) -> None:
    blocks = []
    seen: dict[str, list[tuple[int, int]]] = {}
    for c in evidence.citations:
        assert c.repository == snapshot["repository"] and c.commit == snapshot["commit"]
        raw = snapshot["files"][c.path].encode()
        a, b = c.start_byte, c.end_byte
        assert 0 <= a < b <= len(raw)
        assert c.start == 1 + raw[:a].count(b"\n")
        assert c.end == 1 + raw[: b - 1].count(b"\n")
        prior = seen.setdefault(c.path, [])
        assert all(b <= lo or a >= hi for lo, hi in prior)
        prior.append((a, b))
        blocks.append(c.label + "\n" + raw[a:b].decode())
    assert evidence.text == "\n\n".join(blocks)


def main() -> None:
    snapshot = json.loads(Path("data/validation.json").read_text(encoding="utf8"))
    rows = json.loads(Path("data/phase5-validation.json").read_text(encoding="utf8"))
    encoding = tiktoken.get_encoding("cl100k_base")
    model = BGE()
    timer = Timed(model)
    start = perf_counter()
    model.score(
        rows[0]["query"],
        [SearchResult.model_validate(h).document for h in rows[0]["hits"][:4]],
    )
    warmup = perf_counter() - start
    print(model.device, torch.__version__, warmup, flush=True)
    results: list[dict[str, Any]] = []
    for i, row in enumerate(rows, 1):
        hits = [SearchResult.model_validate(h) for h in row["hits"]]
        assert len(hits) == 50
        ordered = rank(row["query"], hits, timer)
        if ordered.fallback:
            raise RuntimeError(ordered.fallback)
        record = {"query": row["query"], "retrieval_ms": row["retrieval_ms"]}
        path, pos = row["path"], row["byte"]
        for size in (0, 20, 50):
            docs = (
                [x.hit.document for x in ordered.items if x.original_rank <= size]
                if size
                else [h.document for h in hits]
            )
            labels = [
                "target"
                if d.metadata["path"] == path
                and d.metadata["start_byte"] <= pos < d.metadata["end_byte"]
                else str(n)
                for n, d in enumerate(docs)
            ]
            metrics = ranking_metrics(labels, {"target"}, 10)
            evidence = assemble(docs[:5], 1024, encoding)
            verify(evidence, snapshot)
            assert (
                evidence.tokens == len(encoding.encode_ordinary(evidence.text)) <= 1024
            )
            record[str(size)] = dict(
                rank=labels.index("target") + 1 if "target" in labels else 0,
                recall5=float("target" in labels[:5]),
                recall10=metrics["recall"],
                mrr10=metrics["mrr"],
                ndcg10=metrics["ndcg"],
                scoring_ms=timer.ms[size],
                tokens=evidence.tokens,
                citations=len(evidence.citations),
                context_hit=int(
                    any(
                        c.path == path and c.start_byte <= pos < c.end_byte
                        for c in evidence.citations
                    )
                ),
            )
        results.append(record)
        if i % 5 == 0:
            print(i, record["50"]["scoring_ms"], flush=True)
    summary = {}
    for key in ("0", "20", "50"):
        values = [r[key] for r in results]
        times = [v["scoring_ms"] for v in values]
        summary[key] = {
            field: mean(v[field] for v in values)
            for field in (
                "recall5",
                "recall10",
                "mrr10",
                "ndcg10",
                "tokens",
                "context_hit",
                "scoring_ms",
            )
        }
        summary[key].update(
            p50_ms=median(times),
            p95_ms=quantiles(times, n=100, method="inclusive")[94],
            max_tokens=max(v["tokens"] for v in values),
        )
    print(summary)
    output = dict(
        revision=REVISION,
        torch=torch.__version__,
        device=torch.cuda.get_device_name() if model.device == "cuda" else "cpu",
        warmup_s=warmup,
        peak_cuda_allocated=torch.cuda.max_memory_allocated()
        if model.device == "cuda"
        else None,
        batch_size=model.batch_size,
        budget=1024,
        summary=summary,
        queries=results,
    )
    Path("benchmarks/results/reranking-validation.json").write_text(
        json.dumps(output, indent=2) + "\n", encoding="utf8"
    )


if __name__ == "__main__":
    main()
