"""Opt in to ephemeral end-to-end checks on a trusted local CodeAtlas stack."""

import asyncio
import hashlib
import json
import os
import secrets
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from dotenv import load_dotenv
from fastapi.testclient import TestClient
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import streamable_http_client
from rq import SimpleWorker
from rq.serializers import JSONSerializer

from codeatlas.api.http import create_app
from codeatlas.sync.jobs import queue

BASE = "/v1/repositories/demo"
TOOLS: dict[str, dict[str, str | int]] = {
    "find_symbol": {"symbol": "cost"},
    "search_code": {"query": "calculate price cost"},
    "get_file_context": {"path": "core.py", "start": 1, "end": 3},
    "get_call_graph": {"symbol": "cost"},
    "find_references": {"symbol": "cost"},
    "analyze_impact": {"target": "cost"},
    "get_related_tests": {"target": "cost"},
    "get_repo_structure": {},
}


def worker() -> None:
    q = queue()
    SimpleWorker([q], connection=q.connection, serializer=JSONSerializer).work(
        burst=True, logging_level="CRITICAL"
    )


async def check(session: ClientSession, sha: str, all_tools: bool) -> None:
    await session.initialize()
    discovered = (await session.list_tools()).tools
    assert {t.name for t in discovered} == set(TOOLS)
    assert all(
        t.annotations and t.annotations.readOnlyHint and t.outputSchema
        for t in discovered
    )
    for name, args in TOOLS.items():
        if not all_tools and name != "find_symbol":
            continue
        response = await session.call_tool(
            name, dict(repository="demo", commit=sha, **args)
        )
        assert not response.isError, name
        data = response.structuredContent
        assert data and data["commit"] == sha and data["repository"] == "demo"
        assert data["items"], name
        for item in data["items"]:
            assert (
                item["path"] in {"core.py", "test_core.py", "ui.py"}
                and 1 <= item["start"] <= item["end"]
            )
        if name == "find_symbol":
            assert data["items"][0]["start"] == 2
        if name == "get_file_context":
            assert (
                data["items"][0]["text"] == "\ndef cost(price):\n    return price * 2\n"
            )
        if name == "search_code":
            assert data["items"][0]["score"] > 0
    denied = await session.call_tool(
        "find_symbol", {"repository": "private", "symbol": "cost"}
    )
    assert denied.isError and "repository_forbidden" in str(denied.content)
    invalid = await session.call_tool(
        "get_call_graph", {"repository": "demo", "symbol": "cost", "depth": 10}
    )
    assert invalid.isError


async def stdio(sha: str) -> None:
    cfg = StdioServerParameters(
        command=sys.executable,
        args=["-m", "codeatlas.api.mcp"],
        env={
            k: v
            for k, v in os.environ.items()
            if k.startswith(("ATLAS_", "CODEATLAS_", "QDRANT_", "NEO4J_", "HF_"))
        },
    )
    async with (
        stdio_client(cfg) as (read, write),
        ClientSession(read, write) as session,
    ):
        await check(session, sha, False)


async def http(sha: str, token: str) -> None:
    app = create_app()
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), headers={"X-API-Key": token}
        ) as client,
    ):
        async with (
            streamable_http_client(
                "http://127.0.0.1:8000/mcp/", http_client=client
            ) as (read, write, _),
            ClientSession(read, write) as session,
        ):
            await check(session, sha, True)


@pytest.mark.skipif(
    os.getenv("ATLAS_LIVE_API") != "1", reason="requires local Docker stack"
)
def test_live(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    load_dotenv(".env")
    root = tmp_path / "repo"
    root.mkdir()

    def git(*args: str) -> str:
        return (
            subprocess.check_output(
                [
                    "git",
                    "-C",
                    str(root),
                    "-c",
                    "core.hooksPath=" + os.devnull,
                    "-c",
                    "user.name=Fixture",
                    "-c",
                    "user.email=fixture@example.invalid",
                    "-c",
                    "commit.gpgsign=false",
                    "-c",
                    "core.autocrlf=false",
                    *args,
                ]
            )
            .decode()
            .strip()
        )

    git("init")
    (root / "core.py").write_bytes(b"\ndef cost(price):\n    return price * 2\n")
    (root / "ui.py").write_bytes(
        b"from core import cost\ndef total(): return cost(3)\ndef callback(): return cost\n"
    )
    (root / "test_core.py").write_bytes(
        b"from core import cost\ndef test_cost(): assert cost(2)==4\n"
    )
    git("add", ".")
    git("commit", "-m", "local fixture")
    sha = git("rev-parse", "HEAD")
    token = secrets.token_hex(32)
    monkeypatch.setenv("ATLAS_QUEUE", "fixture-" + uuid4().hex)
    monkeypatch.setenv(
        "ATLAS_REPOS",
        json.dumps({"demo": str(root), "private": str(tmp_path / "unrelated")}),
    )
    monkeypatch.setenv(
        "ATLAS_GRANTS",
        json.dumps({hashlib.sha256(token.encode()).hexdigest(): {"demo": "admin"}}),
    )
    monkeypatch.setenv("ATLAS_CLIENT_KEY", token)
    headers = {"X-API-Key": token}
    with TestClient(create_app(), headers=headers) as api:
        assert api.get("/ready").status_code == 200
        try:
            for action in ("ingest", "reindex"):
                response = api.post(BASE + "/" + action)
                assert response.status_code == 202, response.text
                jid = response.json()["job_id"]
                worker()
                status = api.get(BASE + "/status", params={"job_id": jid}).json()
                assert status["status"] == "finished" and status["commit"] == sha, (
                    status
                )
            (root / "core.py").write_bytes(b"uncommitted")
            assert (
                api.post(BASE + "/context", json=TOOLS["get_file_context"]).json()[
                    "items"
                ][0]["start"]
                == 1
            )
            assert (
                api.post(
                    BASE + "/search", json={"query": "cost", "commit": "0" * 40}
                ).status_code
                == 409
            )
            assert (
                api.post(BASE + "/search", json={"query": "cost", "limit": 1}).json()[
                    "next_offset"
                ]
                == 1
            )
            assert api.post(
                BASE + "/graph", json={"target": "cost", "mode": "callers"}
            ).json()["items"]
            assert api.post(BASE + "/query", json={"query": "Who calls cost?"}).json()[
                "evidence"
            ]["citations"]
            workspace = api.get("/v1/workspace").json()
            (row,) = workspace["repositories"]
            assert (
                row["files"] == 3
                and row["symbols"] == 4
                and row["history"][0]["commit"] == sha
            )
            assert row["activity"][0]["status"] == "finished"
            assert (
                api.post(
                    "/v1/repositories", json={"url": "https://github.com/example/demo"}
                ).status_code
                == 403
            )
            assert (
                api.post(BASE + "/sync", json={"commit": "1" * 40}).status_code == 422
            )
            for mode in ["exact", "sparse", "dense", "hybrid", "graph"]:
                res = api.post(
                    BASE + "/search",
                    json={
                        "query": "cost",
                        "mode": mode,
                        "language": "python",
                        "path": "core.py",
                    },
                )
                assert res.status_code == 200 and res.json()["items"], mode
                assert all(hit["path"] == "core.py" for hit in res.json()["items"])
            events = [
                json.loads(line)
                for line in api.post(
                    BASE + "/stream", json={"query": "Who calls cost?"}
                ).iter_lines()
            ]
            assert events[0]["result"]["evidence"]["citations"] and events[-1]["done"]
            asyncio.run(stdio(sha))
            asyncio.run(http(sha, token))
        finally:
            assert (
                api.delete(BASE, headers={"X-Confirm-Repository": "demo"}).status_code
                == 200
            )
        assert api.get(BASE + "/status").json()["status"] == "unindexed"
