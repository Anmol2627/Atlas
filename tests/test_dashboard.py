import hashlib
import secrets
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from codeatlas.api import dashboard
from codeatlas.api.http import create_app


def test_registry(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    credential = secrets.token_hex(32)
    monkeypatch.setenv(
        "ATLAS_DASHBOARD_ADMIN", hashlib.sha256(credential.encode()).hexdigest()
    )
    monkeypatch.setenv("ATLAS_REPOS", "{}")
    monkeypatch.setenv("ATLAS_GRANTS", "{}")
    monkeypatch.setattr(dashboard, "CATALOG", tmp_path / "catalog.json")
    monkeypatch.setattr(dashboard, "fetch", lambda host, path: b'[{"name":"develop"}]')
    headers = {"X-API-Key": credential}
    with TestClient(create_app()) as api:
        url = "/v1/repositories"
        repo = {"url": "https://github.com/example/project"}
        assert api.post(url, json=repo).status_code == 401
        for invalid in (
            "http://localhost",
            "https://github.com/../project",
            "file:///etc/passwd",
        ):
            assert (
                api.post(url, headers=headers, json={"url": invalid}).status_code == 422
            )
        alias = api.post(url, json=repo, headers=headers).json()["repository"]
        assert api.post(url, json=repo, headers=headers).status_code == 409
    app = create_app()
    with TestClient(app, headers=headers) as api:
        assert api.get(f"{url}/{alias}/branches").json() == ["develop"]
        assert (
            api.post(f"{url}/{alias}/sync", json={"branch": "unknown"}).status_code
            == 422
        )
        dashboard.remove(app.state.service.registry, alias)
        assert dashboard.saved() == []
        assert api.get(f"{url}/{alias}/branches").status_code == 403
