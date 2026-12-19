import hmac
import json
import os
from pathlib import Path
from typing import Any
from unittest.mock import Mock

import pytest
from fakeredis import FakeRedis
from fastapi.testclient import TestClient
from pgserver.postgres_server import get_server
from rq import Queue, SimpleWorker
from rq.serializers import JSONSerializer

from codeatlas.sync import jobs
from codeatlas.sync.webhook import app


def test_push_and_worker(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    client = TestClient(app)
    redis = FakeRedis()
    queue = Queue("codeatlas", connection=redis, serializer=JSONSerializer)
    monkeypatch.setattr(jobs, "queue", lambda: queue)
    secret = os.urandom(32).hex()
    allowed = "https://github.com/example/repo"
    monkeypatch.setenv("GITHUB_WEBHOOK_SECRET", secret)
    monkeypatch.setenv("ATLAS_WEBHOOK_REPOSITORY", allowed)
    body = {
        "repository": {
            "full_name": "Example/Repo",
            "default_branch": "main",
            "private": False,
        },
        "after": "1" * 40,
        "ref": "refs/heads/main",
    }

    def post(payload: dict[str, Any], tamper: bool = False) -> Any:
        raw = json.dumps(payload).encode()
        sig = hmac.digest(secret.encode(), raw, "sha256").hex()
        return client.post(
            "/webhooks/github",
            content=raw + (b" " if tamper else b""),
            headers={
                "X-Hub-Signature-256": "sha256=" + sig,
                "X-GitHub-Delivery": "id-123",
                "X-GitHub-Event": "push",
            },
        )

    assert post(body, True).status_code == 403
    assert (
        post(
            body | {"repository": {"full_name": "other/repo", "private": False}}
        ).status_code
        == 403
    )
    assert post(body | {"ref": "refs/heads/dev"}).json() == {"status": "ignored"}
    assert len(queue) == 0
    with get_server(tmp_path / "db") as server:
        monkeypatch.setenv("CODEATLAS_DATABASE_URL", server.get_uri())
        first = post(body)
        assert first.status_code == 202 and first.json() == post(body).json()
        jid = first.json()["job"]
        assert len(queue) == 1
        job = queue.fetch_job(jid)
        assert job and job.timeout == 1800 and job.retries_left == 2
        second = jobs.submit(allowed)
        assert jobs.inspect_job(second, True)["status"] == "canceled"
        task = Mock(side_effect=[RuntimeError("transient"), {"status": "published"}])
        monkeypatch.setattr(jobs, "execute", task)
        SimpleWorker([queue], connection=redis, serializer=JSONSerializer).work(
            burst=True, logging_level="CRITICAL"
        )
        assert task.call_count == 2
        assert jobs.inspect_job(jid)["result"] == {"status": "published"}
        assert post(body).json() == first.json() and len(queue) == 0
        jobs.forget(second)
        jobs.forget(jid)
        assert not queue.fetch_job(jid)
        assert not redis.exists("atlas:stop:" + second)
