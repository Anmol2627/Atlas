"""Loopback REST and stateless authenticated Streamable HTTP."""

import asyncio
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, Header, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from fastapi.security import APIKeyHeader
from fastapi.staticfiles import StaticFiles
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from starlette.datastructures import Headers
from starlette.exceptions import HTTPException
from starlette.types import ASGIApp, Receive, Scope, Send

from codeatlas.ops import DEPTH, Boundary, configure_logs
from codeatlas.sync import jobs

from . import dashboard
from .access import settings
from .contracts import (
    Alias,
    Error,
    Failure,
    FileQuery,
    GraphQuery,
    Health,
    Question,
    Result,
    Search,
    Status,
)
from .mcp import credential, tools
from .service import Service


def failure(exc: Failure) -> JSONResponse:
    return JSONResponse(Error(error=exc.code).model_dump(), status_code=exc.status)


class Protected:
    def __init__(self, app: ASGIApp, service: Service):
        self.app, self.service = app, service

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        key = Headers(scope=scope).get("x-api-key", "")
        try:
            self.service.registry.authenticate(key)
        except Failure as exc:
            await failure(exc)(scope, receive, send)
            return
        reset = credential.set(key)
        try:
            await self.app(scope, receive, send)
        finally:
            credential.reset(reset)


async def key(
    request: Request,
    value: Annotated[
        str | None, Depends(APIKeyHeader(name="X-API-Key", auto_error=False))
    ],
) -> str:
    request.app.state.service.registry.authenticate(value or "")
    return value or ""


Key = Annotated[str, Depends(key)]
BASE = "/v1/repositories/{repository}"


def create_app(service: Service | None = None) -> FastAPI:
    if os.getenv("ATLAS_LOG_JSON", "true") == "true" and service is None:
        configure_logs()
    core = service or Service(settings())
    if service is None:
        dashboard.restore(core.registry)
    server = tools(core)
    transport = server.streamable_http_app()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        try:
            async with server.session_manager.run():
                yield
        finally:
            await asyncio.to_thread(core.close)

    app = FastAPI(
        title="CodeAtlas",
        version="1.0.0",
        lifespan=lifespan,
        responses={
            n: {"model": Error}
            for n in (400, 401, 403, 404, 409, 413, 422, 429, 503, 504)
        },
    )
    app.state.service = core
    app.add_middleware(Boundary, core=core)

    @app.get("/metrics", include_in_schema=False)
    def metrics() -> Response:
        try:
            DEPTH.set(jobs.queue().count)
        except Exception:
            DEPTH.set(-1)
        return Response(
            generate_latest(), headers={"Content-Type": CONTENT_TYPE_LATEST}
        )

    app.mount("/mcp", Protected(transport, core))

    @app.exception_handler(Failure)
    async def domain(request: Request, exc: Failure) -> JSONResponse:
        return failure(exc)

    @app.exception_handler(RequestValidationError)
    async def invalid(request: Request, exc: RequestValidationError) -> JSONResponse:
        return failure(Failure(422, "invalid_request"))

    @app.exception_handler(HTTPException)
    async def http(request: Request, exc: HTTPException) -> JSONResponse:
        return failure(Failure(exc.status_code, "http_error"))

    def manage(
        token: str, repository: str, action: str, job_id: str | None = None
    ) -> Status:
        try:
            return core.manage(token, repository, action, job_id)
        except Failure:
            raise
        except Exception:
            raise Failure(503, "backend_unavailable") from None

    @app.get("/health")
    def health() -> Health:
        return Health(status="alive")

    @app.get("/ready")
    async def ready() -> Health:
        try:
            if await asyncio.wait_for(asyncio.to_thread(core.ready), 10):
                return Health(status="ready")
        except Exception:
            pass
        raise Failure(503, "not_ready")

    @app.post(BASE + "/ingest", status_code=202)
    def ingest(repository: Alias, token: Key) -> Status:
        return manage(token, repository, "ingest")

    @app.post(BASE + "/reindex", status_code=202)
    def reindex(repository: Alias, token: Key) -> Status:
        return manage(token, repository, "reindex")

    @app.get(BASE + "/status")
    def status(
        repository: Alias,
        token: Key,
        job_id: Annotated[str | None, Query(pattern="^[0-9a-f]{32}$")] = None,
    ) -> Status:
        return manage(token, repository, "status", job_id)

    @app.delete(BASE)
    def delete(
        repository: Alias,
        token: Key,
        confirm: Annotated[str, Header(alias="X-Confirm-Repository")],
    ) -> Status:
        if confirm != repository:
            raise Failure(400, "confirmation_required")
        result = manage(token, repository, "delete")
        dashboard.remove(core.registry, repository)
        return result

    @app.post(BASE + "/search")
    async def search(repository: Alias, payload: Search, token: Key) -> Result:
        return await core.read(token, repository, payload)

    @app.post(BASE + "/query")
    async def query(repository: Alias, payload: Question, token: Key) -> Result:
        return await core.read(token, repository, payload)

    @app.post(BASE + "/graph")
    async def graph(repository: Alias, payload: GraphQuery, token: Key) -> Result:
        return await core.read(token, repository, payload)

    @app.post(BASE + "/context")
    async def context(repository: Alias, payload: FileQuery, token: Key) -> Result:
        return await core.read(token, repository, payload)

    dashboard.mount(app, core)
    if Path("frontend/dist/index.html").exists():
        app.mount(
            "/", StaticFiles(directory="frontend/dist", html=True), name="dashboard"
        )
    return app
