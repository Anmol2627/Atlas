import hashlib
import secrets
import time
from pathlib import Path
from unittest.mock import Mock

from fastapi.testclient import TestClient

from codeatlas.api.access import Registry
from codeatlas.api.contracts import Item, Result
from codeatlas.api.http import create_app
from codeatlas.api.service import Service

BASE = "/v1/repositories/demo"


def test_rest_boundary(tmp_path: Path) -> None:
    token = secrets.token_hex(32)
    service = Service(
        Registry(
            repositories={"demo": str(tmp_path), "other": str(tmp_path / "other")},
            grants={hashlib.sha256(token.encode()).hexdigest(): {"demo": "read"}},
        )
    )
    read = Mock(return_value=Result(repository="demo", commit="a" * 40, items=[]))
    service._read = read  # type: ignore[method-assign]
    headers = {"X-API-Key": token}
    with TestClient(create_app(service)) as api:
        assert api.get("/health").json()["status"] == "alive"
        assert api.get("/docs").status_code == 200
        schema = api.get("/openapi.json").json()
        assert schema["paths"]["/v1/repositories/{repository}/search"]["post"][
            "security"
        ]
        assert api.post("/mcp/").status_code == 401
        assert api.post(BASE + "/search", json={"query": "foo"}).status_code == 401
        assert (
            api.get(BASE + "/status", headers={"X-API-Key": "invalid"}).status_code
            == 401
        )
        assert api.post(BASE + "/ingest", headers=headers).status_code == 403
        assert api.post(BASE + "/reindex", headers=headers).status_code == 403
        assert (
            api.delete(
                BASE, headers={**headers, "X-Confirm-Repository": "demo"}
            ).status_code
            == 403
        )
        assert (
            api.post(
                "/v1/repositories/other/search", headers=headers, json={"query": "x"}
            ).status_code
            == 403
        )
        for path, value in [
            ("search", {"query": " "}),
            ("search", {"query": "q", "limit": 21}),
            ("query", {"query": "q", "collection": "other"}),
            ("context", {"path": "f", "start": 1, "end": 101}),
            ("graph", {"mode": "callers", "target": "a", "depth": 5}),
        ]:
            invalid = api.post(BASE + "/" + path, json=value, headers=headers)
            assert (
                invalid.status_code == 422
                and invalid.json()["error"] == "invalid_request"
            )
        read.assert_not_called()
        assert (
            api.post(
                BASE + "/search", headers=headers, json={"query": "cost"}
            ).status_code
            == 200
        )
        read.return_value = Result(
            repository="demo",
            commit="a" * 40,
            items=[Item(path="f", start=1, end=1, text="x" * 35000)],
        )
        assert (
            api.post(
                BASE + "/search", headers=headers, json={"query": "cost"}
            ).status_code
            == 413
        )
        service.timeout = 0.01
        read.side_effect = lambda *args: time.sleep(0.15)
        assert (
            api.post(
                BASE + "/search", headers=headers, json={"query": "cost"}
            ).status_code
            == 504
        )
