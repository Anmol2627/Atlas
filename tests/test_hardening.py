import hashlib
import logging
import secrets
from pathlib import Path
from unittest.mock import Mock

import fakeredis
import pytest
from fastapi.testclient import TestClient
from redis.exceptions import RedisError

from codeatlas.api import cache
from codeatlas.api.access import Registry
from codeatlas.api.contracts import Result, Search
from codeatlas.api.http import create_app
from codeatlas.api.service import Service
from codeatlas.ingestion import sources
from codeatlas.ingestion.models import Repository
from codeatlas.ingestion.pipeline import analyze
from codeatlas.ingestion.snapshot import git_command, github
from codeatlas.ops import SafeLog, redact
from codeatlas.safety import member, sensitive

SHA = "a" * 40
REPO = Repository(identity="test", branch=None, commit=SHA)


@pytest.mark.parametrize(
    "path",
    [
        "../x.py",
        "/x.py",
        "foo//a.py",
        "x:y.py",
        "a\\b.py",
        "x\n.py",
        "./a.py",
        "a/" * 50 + "x.py",
    ],
)
def test_unsafe_names(path: str) -> None:
    assert not member(path)
    with pytest.raises(ValueError):
        analyze(REPO, {path: b""})


def test_bounds_and_links(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        github("https://github.com/org-/project")
    with pytest.raises(ValueError):
        analyze(REPO, {".gitignore": b"a\n" * 5000})
    (tmp_path / ".git/objects/info").mkdir(parents=True)
    (tmp_path / ".git/objects/info/alternates").write_text("outside")
    with pytest.raises(ValueError, match="external_git_storage"):
        git_command(tmp_path)


def test_reject_link(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    git = tmp_path / ".git"
    git.mkdir()
    config = git / "config"
    config.touch()
    original = Path.is_symlink
    monkeypatch.setattr(Path, "is_symlink", lambda p: p == config or original(p))
    with pytest.raises(ValueError, match="unsafe_git_storage"):
        git_command(tmp_path)


def test_filter_and_logging(tmp_path: Path) -> None:
    secret = secrets.token_hex(21)
    raw = f'api_key = "{secret}"'.encode()
    assert sensitive(raw)
    (tmp_path / "module.py").write_bytes(raw)
    assert not list(sources(tmp_path))
    assert analyze(REPO, {"module.py": raw}).skipped == {"sensitive": 1}
    assert secret not in redact("X-API-Key: " + secret)
    assert secret not in SafeLog().format(
        logging.LogRecord("http", 40, "", 0, secret, (), None)
    )


def test_cache_isolation(monkeypatch: pytest.MonkeyPatch) -> None:
    db = fakeredis.FakeRedis()
    monkeypatch.setattr(cache, "client", lambda: db)
    monkeypatch.setenv("REDIS_URL", "redis://localhost")
    monkeypatch.setenv("ATLAS_CACHE_SECRET", secrets.token_hex(32))
    monkeypatch.setenv("ATLAS_MODEL", "mini")
    monkeypatch.setenv("ATLAS_STRATEGY", "ast")
    q = Search(query="private text")
    key = cache.address("repo", "one", SHA, "collection", q)
    result = Result(repository="one", commit=SHA, items=[])
    cache.put(key, result)
    assert cache.get(key, "one", SHA) == result and "private" not in key
    assert cache.get(key, "other", SHA) is None
    assert cache.get(key, "one", "b" * 40) is None
    keys = {
        key,
        cache.address("other", "one", SHA, "collection", q),
        cache.address("repo", "one", "b" * 40, "collection", q),
        cache.address("repo", "one", SHA, "next", q),
        cache.address(
            "repo", "one", SHA, "collection", Search(query=q.query, mode="dense")
        ),
    }
    for k, v in (("ATLAS_STRATEGY", "fixed"), ("ATLAS_MODEL", "code")):
        monkeypatch.setenv(k, v)
        keys.add(cache.address("repo", "one", SHA, "collection", q))
    assert len(keys) == 7
    db.set(key, b"tampered")
    assert cache.get(key, "one", SHA) is None
    monkeypatch.setattr(cache, "client", Mock(side_effect=RedisError()))
    cache.put(key, result)
    assert cache.get(key, "one", SHA) is None


def test_boundary(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    key = secrets.token_hex(32)
    monkeypatch.setenv("ATLAS_RATE_PER_MINUTE", "5")
    core = Service(
        Registry(
            repositories={"public": str(tmp_path), "other": str(tmp_path / "other")},
            grants={hashlib.sha256(key.encode()).hexdigest(): {"public": "read"}},
        )
    )
    spy = Mock()
    monkeypatch.setattr(core, "_read", spy)
    with TestClient(create_app(core), headers={"X-API-Key": key}) as api:
        for path, body in (
            ("graph", {"mode": "members", "target": "."}),
            ("search", {"query": "abc"}),
            ("context", {"path": "a", "start": 1, "end": 2}),
        ):
            response = api.post("/v1/repositories/other/" + path, json=body)
            assert (
                response.status_code == 403
                and len(response.headers["x-request-id"]) == 32
            )
        assert api.post("/mcp/", content=b"x" * 65537).status_code == 413
        assert (
            api.post(
                "/v1/repositories/public/search",
                content=iter([b"x" * 32000, b"x" * 35000]),
            ).status_code
            == 413
        )
        limited = api.get("/v1/workspace")
        assert limited.status_code == 429 and limited.headers["retry-after"]
        spy.assert_not_called()
        metrics = api.get("/metrics").text
        assert "atlas_http_seconds" in metrics and key not in metrics
        assert 'status="429"' in metrics and "abc" not in metrics
