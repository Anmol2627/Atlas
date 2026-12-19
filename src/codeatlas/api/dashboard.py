"""Workspace projections and operator-only public GitHub registration."""

import hashlib
import json
import os
from collections.abc import Iterator
from pathlib import Path
from threading import Lock
from typing import Any

from fastapi import FastAPI
from fastapi.responses import StreamingResponse
from psycopg import Error as DatabaseError
from pydantic import Field

from codeatlas.ingestion.snapshot import fetch, github
from codeatlas.sync import jobs
from codeatlas.sync.index import identity, writer
from codeatlas.sync.plan import Manifest

from .access import Registry
from .contracts import Alias, Contract, Failure, Question, Result, Sha, Status, Text
from .service import Service

CATALOG = Path("data/dashboard-repositories.json")
LOCK = Lock()


class Registration(Contract):
    url: Text


class Selection(Contract):
    branch: str | None = Field(None, min_length=1, max_length=200)
    commit: Sha | None = None


def admin_id() -> str:
    return os.getenv("ATLAS_DASHBOARD_ADMIN", "")


def is_admin(token: str) -> bool:
    return hashlib.sha256(token.encode()).hexdigest() == admin_id()


def alias_for(url: str) -> str:
    return "gh-" + hashlib.sha256(identity(url).encode()).hexdigest()[:20]


def saved() -> list[str]:
    if not CATALOG.exists():
        return []
    urls = json.loads(CATALOG.read_text(encoding="utf8"))
    if not isinstance(urls, list) or any(not github(url) for url in urls):
        raise ValueError("invalid catalog")
    return urls


def store(urls: list[str]) -> None:
    CATALOG.parent.mkdir(exist_ok=True)
    tmp = CATALOG.with_suffix(".tmp")
    tmp.write_text(json.dumps(urls), encoding="utf8")
    tmp.replace(CATALOG)


def install(registry: Registry, url: str) -> str:
    alias = alias_for(url)
    if (
        alias in registry.repositories
        or any(alias in grants for grants in registry.grants.values())
        or identity(url) in map(identity, registry.repositories.values())
    ):
        raise Failure(409, "already_registered")
    registry.repositories[alias] = url
    registry.grants[admin_id()][alias] = "admin"
    return alias


def restore(registry: Registry) -> None:
    if admin_id():
        if len(bytes.fromhex(admin_id())) != 32:
            raise ValueError("expected SHA-256 digest")
        registry.grants.setdefault(admin_id(), {})
        for url in saved():
            install(registry, url)


def remove(registry: Registry, alias: str) -> None:
    with LOCK:
        source = registry.repositories.get(alias)
        if source and alias.startswith("gh-") and source in saved():
            store([url for url in saved() if url != source])
            registry.repositories.pop(alias)
            registry.grants[admin_id()].pop(alias)


def branches(url: str) -> list[str]:
    try:
        slug = github(url)
        rows = json.loads(
            fetch("api.github.com", f"/repos/{slug}/branches?per_page=100")
        )
        return [str(r["name"]) for r in rows]
    except (ValueError, OSError, KeyError, TypeError):
        raise Failure(422, "github_unavailable_or_private") from None


def overview(core: Service, token: str) -> dict[str, Any]:
    with LOCK:
        roles = core.registry.authenticate(token).copy()
        repos = core.registry.repositories.copy()
    rows = []
    with writer(jobs.required("CODEATLAS_DATABASE_URL"), "dashboard:read") as db:
        for alias, role in roles.items():
            if alias not in repos:
                continue
            source = repos[alias]
            key = identity(source)
            head = db.execute(
                "SELECT manifest FROM atlas_heads WHERE repo=%s", (key,)
            ).fetchone()
            manifest = Manifest.model_validate_json(bytes(head[0])) if head else None
            files = symbols = chunks = 0
            if manifest:
                files = len(manifest.paths)
                for artifact in manifest.paths.values():
                    a = manifest.artifacts[artifact]
                    symbols += sum(s.kind != "import" for s in a.facts.symbols)
                    chunks += len(a.chunks)
            history = [
                dict(commit=sha, branch=branch, time=t.isoformat())
                for sha, branch, t in db.execute(
                    "SELECT sha,branch,published FROM atlas_history WHERE repo=%s ORDER BY published DESC LIMIT 20",
                    (key,),
                )
            ]
            activity = []
            for jid, queued in db.execute(
                "SELECT id,queued FROM atlas_requests JOIN atlas_jobs USING(id) WHERE repo=%s ORDER BY queued DESC LIMIT 5",
                (key,),
            ):
                try:
                    job = jobs.inspect_job(jid)
                    activity.append(
                        dict(
                            time=queued.isoformat(),
                            status=job["status"],
                            stage=job["stage"],
                        )
                    )
                except ValueError:
                    continue
            remote = source.startswith("https://")
            rows.append(
                dict(
                    alias=alias,
                    name=github(source) if remote else alias,
                    remote=remote,
                    role=role,
                    files=files,
                    symbols=symbols,
                    chunks=chunks,
                    commit=manifest.repo.commit if manifest else None,
                    branch=manifest.repo.branch if manifest else None,
                    history=history,
                    activity=activity,
                )
            )
    return dict(repositories=rows, admin=is_admin(token), generation=can_generate())


def can_generate() -> bool:
    return os.getenv("ATLAS_ALLOW_GENERATION") == "true" and bool(
        os.getenv("LLM_MODEL")
    )


def stream(result: Result, question: Question) -> Iterator[str]:
    from codeatlas.generation.grounded import LangChainChat, grounded

    yield json.dumps({"result": result.model_dump(mode="json")}) + "\n"
    if question.generate and result.sufficient and result.evidence:
        try:
            for claim in grounded(LangChainChat(), question.query, result.evidence):
                yield json.dumps({"claim": claim}) + "\n"
        except Exception:
            yield '{"error":"generation_failed"}\n'
    yield '{"done":true}\n'


def mount(app: FastAPI, core: Service) -> None:
    from .http import BASE, Key

    @app.get("/v1/workspace")
    def workspace(token: Key) -> dict[str, Any]:
        try:
            return overview(core, token)
        except (DatabaseError, ValueError, OSError):
            raise Failure(503, "workspace_unavailable") from None

    @app.post("/v1/repositories", status_code=201)
    def register(payload: Registration, token: Key) -> dict[str, str]:
        if not is_admin(token):
            raise Failure(403, "registration_forbidden")
        try:
            url = "https://github.com/" + github(payload.url)
        except ValueError:
            raise Failure(422, "invalid_github_url") from None
        branches(url)
        with LOCK:
            updated = core.registry.model_copy(deep=True)
            alias = install(updated, url)
            store([*saved(), url])
            core.registry = updated
        return {"repository": alias}

    @app.get(BASE + "/branches")
    def refs(repository: Alias, token: Key) -> list[str]:
        source = core.registry.authorize(token, repository, "write")
        return branches(source) if source.startswith("https://") else []

    @app.post(BASE + "/sync", status_code=202)
    def sync(repository: Alias, payload: Selection, token: Key) -> Status:
        source = core.registry.authorize(token, repository, "write")
        if payload.branch and (
            payload.commit
            or not source.startswith("https://")
            or payload.branch not in branches(source)
        ):
            raise Failure(422, "invalid_branch")
        if payload.commit:
            with writer(
                jobs.required("CODEATLAS_DATABASE_URL"), "dashboard:read"
            ) as db:
                if not db.execute(
                    "SELECT 1 FROM atlas_history WHERE repo=%s AND sha=%s",
                    (identity(source), payload.commit),
                ).fetchone():
                    raise Failure(422, "unknown_revision")
        jid = jobs.submit(source, branch=payload.branch, revision=payload.commit)
        return Status(repository=repository, status="queued", job_id=jid)

    @app.post(BASE + "/stream")
    async def answer(
        repository: Alias, payload: Question, token: Key
    ) -> StreamingResponse:
        if payload.generate and not can_generate():
            raise Failure(409, "generation_disabled")
        result = await core.read(
            token, repository, payload.model_copy(update={"generate": False})
        )
        return StreamingResponse(
            stream(result, payload),
            media_type="application/x-ndjson",
            headers={"Cache-Control": "no-store"},
        )
