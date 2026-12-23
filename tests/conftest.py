"""Shared test storage for disposable PostgreSQL servers."""

import os
from pathlib import Path
from uuid import uuid4

import pytest


@pytest.fixture
def pg_data(tmp_path: Path) -> Path:
    # Windows initdb drops administrator rights. On GitHub-hosted runners
    # its restricted process cannot traverse pytest's private temp root.
    if os.name == "nt" and os.getenv("GITHUB_ACTIONS") == "true":
        root = Path.cwd() / "data" / f"pg-test-{uuid4().hex}"
        root.mkdir(parents=True)
        return root / "db"
    return tmp_path / "db"
