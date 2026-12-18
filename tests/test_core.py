import json
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest

from codeatlas.chunking import windows
from codeatlas.evaluation import metrics
from codeatlas.generation import answer
from codeatlas.ingestion import sources


def test_windows() -> None:
    chunks = list(windows("x.py", "a b\nc d", [(0, 1), (2, 3), (4, 5), (6, 7)], 3, 1))
    assert [(c.text, c.start, c.end) for c in chunks] == [
        ("a b\nc", 1, 2),
        ("c d", 2, 2),
    ]
    assert list(windows("x.py", "", [], 2, 0)) == []


@pytest.mark.parametrize("size,overlap", [(0, 0), (1, 1), (4, -1), (255, 2)])
def test_invalid(size: int, overlap: int) -> None:
    with pytest.raises(ValueError):
        list(windows("x", "", [], size, overlap))


def test_loader(tmp_path: Path) -> None:
    (tmp_path / "x.py").write_bytes(b"raise Exception()\r\n")
    (tmp_path / "bad.js").write_bytes(b"\xff")
    (tmp_path / "binary.py").write_bytes(b"\x00")
    (tmp_path / ".env").write_text("ignore")
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "node_modules" / "x.ts").write_text("ignore")
    assert list(sources(tmp_path)) == [("x.py", "raise Exception()\n")]


def test_metrics() -> None:
    assert metrics(["x", "b", "b", "a"], {"a", "b"}, 3) == {
        "recall": 0.5,
        "hit_rate": 1,
        "mrr": 0.5,
    }
    assert metrics(["x"], {"a"}, 1) == dict.fromkeys(["recall", "hit_rate", "mrr"], 0)
    with pytest.raises(ValueError):
        metrics([], set(), 5)


def test_fixture() -> None:
    queries = json.loads(Path("benchmarks/queries.json").read_text())
    paths = dict(sources(Path("benchmarks/corpus")))
    assert len({q for q, _ in queries}) == 22
    assert len(paths) == 24
    assert all(labels and set(labels) <= paths.keys() for _, labels in queries)


def test_chat(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LLM_MODEL", raising=False)
    with pytest.raises(ValueError):
        answer("q", "evidence")
    monkeypatch.setenv("LLM_MODEL", "test")
    monkeypatch.setenv("LLM_URL", "http://localhost:11434/v1/chat/completions")
    monkeypatch.setenv("OPENAI_API_KEY", "must-not-be-sent")
    monkeypatch.delenv("LLM_API_KEY", raising=False)

    def respond(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == "http://localhost:11434/v1/chat/completions"
        assert "authorization" not in request.headers
        payload = json.loads(request.content)
        assert payload["model"] == "test"
        assert "evidence {raw}" in payload["messages"][1]["content"]
        return httpx.Response(
            200,
            json={
                "id": "test",
                "created": 1,
                "model": "test",
                "object": "chat.completion",
                "choices": [
                    {
                        "index": 0,
                        "finish_reason": "stop",
                        "message": {"role": "assistant", "content": "ok"},
                    }
                ],
            },
        )

    with patch.object(
        httpx.HTTPTransport, "handle_request", side_effect=respond
    ) as post:
        assert answer("q", "evidence {raw}") == "ok"
        post.assert_called_once()
