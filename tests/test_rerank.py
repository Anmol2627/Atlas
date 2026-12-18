import argparse
import json
from collections.abc import Sequence
from unittest.mock import Mock

import pytest
from langchain_core.documents import Document

from codeatlas.retrieval.command import present
from codeatlas.retrieval.context import assemble
from codeatlas.retrieval.engines import ALL, SearchResult
from codeatlas.retrieval.rerank import BGE, rank


class Bytes:
    def encode_ordinary(self, text: str) -> list[int]:
        return list(text.encode())


def doc(text: str, start: int = 0, line: int = 1, commit: str = "c") -> Document:
    return Document(
        page_content=text,
        metadata={
            "repository": "r",
            "path": "x.py",
            "commit": commit,
            "start_byte": start,
            "end_byte": start + len(text.encode()),
            "start": line,
            "end": line + text[:-1].count("\n"),
        },
    )


def hits() -> list[SearchResult]:
    return [
        SearchResult(document=doc(s), score=1 / i, trace={})
        for i, s in enumerate(["first", "second", "third"], 1)
    ]


@pytest.mark.parametrize(
    "mode,flag,limit", [("symbol", True, 1), ("hybrid", False, 1), ("hybrid", None, 20)]
)
def test_search_context(
    mode: str,
    flag: bool | None,
    limit: int,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("ATLAS_RERANK", "true")
    monkeypatch.setenv("ATLAS_CANDIDATES", "20")
    monkeypatch.setattr("tiktoken.get_encoding", lambda _: Bytes())
    scorer = Mock(side_effect=RuntimeError("private"))
    monkeypatch.setattr(BGE, "score", scorer)
    retriever = Mock()
    retriever.search.return_value = hits()
    args = argparse.Namespace(
        mode=mode,
        rerank=flag,
        question="q",
        top_k=1,
        context=True,
        generate=False,
        candidates=None,
        budget=50,
    )
    present(args, retriever, ALL)
    retriever.search.assert_called_once_with("q", limit, ALL)
    captured = capsys.readouterr()
    result = json.loads(captured.out)
    assert result["text"].endswith("first") and result["tokens"] <= 50
    assert "document" not in result["scores"][0]
    assert result["fallback"] == ("RuntimeError" if limit == 20 else None)
    assert scorer.call_count == int(limit == 20)
    assert "private" not in captured.err


def test_scores() -> None:
    original = hits()
    model = Mock()
    model.score.return_value = [-3, 1, 1]
    result = rank("q", original, model)
    assert [r.original_rank for r in result.items] == [2, 3, 1]
    assert result.items[0].hit.score == 0.5
    assert result.items[0].rerank_score == 1
    assert rank("q", original, None).items[0].rerank_score is None
    assert not rank("q", [], model).items
    model.score.assert_called_once()


@pytest.mark.parametrize("scores", [[1.0], [float("nan"), 1, 2], [1, 2, float("inf")]])
def test_invalid_scores(scores: list[float]) -> None:
    model = Mock()
    model.score.return_value = scores
    assert rank("q", hits(), model).fallback == "ValueError"


def test_failure() -> None:
    class Failing:
        def score(self, query: str, documents: Sequence[Document]) -> list[float]:
            raise RuntimeError("private content")

    out = rank("q", hits(), Failing())
    assert out.fallback == "RuntimeError"
    assert all(x.rerank_score is None for x in out.items)
    assert [x.original_rank for x in out.items] == [1, 2, 3]


def test_pair_batches() -> None:
    import torch

    encoder = BGE("cpu", 2)
    tokenizer = Mock()
    tokenizer.return_value.to.return_value = {}
    model = Mock()
    model.side_effect = [
        Mock(logits=torch.tensor([[1.0], [2.0]])),
        Mock(logits=torch.tensor([[3.0]])),
    ]
    encoder.__dict__["components"] = (tokenizer, model)
    assert encoder.score("q", [h.document for h in hits()]) == [1, 2, 3]
    assert tokenizer.call_args_list[0].args[0] == [("q", "first"), ("q", "second")]
    assert tokenizer.call_args_list[1].args[0] == [("q", "third")]


def test_overlap_and_unicode() -> None:
    raw = "α\nβ\nγ\n"
    inputs = [doc("β\n", 3, 2), doc(raw), doc(raw)]
    result = assemble(inputs, 500, Bytes())
    assert result.text.count("β") == 1
    assert [(c.start, c.end) for c in result.citations] == [(2, 2), (1, 1), (3, 3)]
    for c in result.citations:
        assert (
            c.label + "\n" + raw.encode()[c.start_byte : c.end_byte].decode()
            in result.text
        )
    assert (
        len(assemble([doc(raw), doc(raw, commit="other")], 500, Bytes()).citations) == 2
    )


def test_parent_and_budget() -> None:
    parent = "def f():\n    return 42"
    child = doc("return 42", 13, 2)
    child.metadata.update(
        context=parent, parent_start=1, parent_start_byte=0, parent_end_byte=len(parent)
    )
    got = assemble([child, child], 100, Bytes())
    assert got.text.endswith(parent) and len(got.citations) == 1
    assert (got.citations[0].start, got.citations[0].end) == (1, 2)
    for budget in range(100):
        ctx = assemble([child, doc("more", 40, 5)], budget, Bytes())
        assert ctx.tokens == len(ctx.text.encode()) <= budget
    assert assemble([child], 30, Bytes()).text.endswith("return 42")
    assert not assemble([child], 0, Bytes()).citations
    with pytest.raises(ValueError):
        assemble([child], -1, Bytes())
