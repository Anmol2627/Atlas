"""Joint query/document relevance scoring. Model loading is strictly opt-in."""

from collections.abc import Sequence
from functools import cached_property
from itertools import batched
from math import isfinite
from pathlib import Path
from typing import Any, Protocol

from langchain_core.documents import Document
from pydantic import BaseModel

from .engines import SearchResult

MODEL = "BAAI/bge-reranker-v2-m3"
REVISION = "953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e"
ROOT = Path("data/reranker")


class Reranker(Protocol):
    def score(self, query: str, documents: Sequence[Document]) -> list[float]: ...


class BGE:
    def __init__(self, device: str = "auto", batch_size: int = 4):
        if device not in {"auto", "cpu", "cuda"} or batch_size < 1:
            raise ValueError("Expected auto/cpu/cuda and a positive batch size")
        self.device = device
        self.batch_size = batch_size

    @cached_property
    def components(self) -> tuple[Any, Any]:
        import torch
        from transformers import AutoModelForSequenceClassification, AutoTokenizer

        if self.device == "auto":
            self.device = "cuda" if torch.cuda.is_available() else "cpu"
        tokenizer = AutoTokenizer.from_pretrained(
            ROOT, local_files_only=True, trust_remote_code=False
        )
        model = AutoModelForSequenceClassification.from_pretrained(
            ROOT,
            local_files_only=True,
            trust_remote_code=False,
            use_safetensors=True,
            dtype=torch.float16 if self.device == "cuda" else torch.float32,
        )
        return tokenizer, model.to(self.device).eval()

    def score(self, query: str, documents: Sequence[Document]) -> list[float]:
        if not documents:
            return []
        import torch

        tokenizer, model = self.components
        scores: list[float] = []
        with torch.inference_mode():
            for group in batched(documents, self.batch_size):
                inputs = tokenizer(
                    [(query, doc.page_content) for doc in group],
                    padding=True,
                    truncation=True,
                    max_length=512,
                    return_tensors="pt",
                ).to(self.device)
                logits = model(**inputs).logits
                scores.extend(logits.reshape(-1).float().cpu().tolist())
        return scores


class ScoredHit(BaseModel):
    hit: SearchResult
    original_rank: int
    rerank_score: float | None = None


class Ranking(BaseModel):
    items: list[ScoredHit]
    fallback: str | None = None


def rank(
    query: str, candidates: Sequence[SearchResult], reranker: Reranker | None
) -> Ranking:
    original = [ScoredHit(hit=h, original_rank=i) for i, h in enumerate(candidates, 1)]
    if not original or reranker is None:
        return Ranking(items=original)
    try:
        scores = reranker.score(query, [h.document for h in candidates])
        if len(scores) != len(original) or not all(isfinite(s) for s in scores):
            raise ValueError("invalid reranker output")
        order = sorted(range(len(scores)), key=scores.__getitem__, reverse=True)
        return Ranking(
            items=[
                ScoredHit(
                    hit=candidates[i], original_rank=i + 1, rerank_score=scores[i]
                )
                for i in order
            ]
        )
    except Exception as exc:
        # A partially scored list has no coherent ordering. Avoid logging query text.
        return Ranking(items=original, fallback=type(exc).__name__)
