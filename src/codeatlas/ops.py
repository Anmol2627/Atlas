"""Operational signals with bounded labels and no user-supplied text."""

import json
import logging
import os
import re
import time
from contextvars import ContextVar
from typing import Any
from uuid import uuid4

from prometheus_client import Counter, Gauge, Histogram
from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from codeatlas.safety import SECRETS

REQUEST = ContextVar("request", default="")
HTTP = Histogram(
    "atlas_http_seconds", "Complete HTTP duration", ["operation", "status"]
)
ERRORS = Counter("atlas_api_errors", "Non-success responses", ["status"])
READ = Histogram(
    "atlas_retrieval_seconds", "Authorized reads including storage", ["mode"]
)
RANK = Histogram("atlas_rerank_seconds", "Candidate scoring")
INDEX = Histogram(
    "atlas_index_seconds",
    "Worker indexing duration",
    ["outcome"],
    buckets=(1, 5, 10, 30, 60, 120, 300, 900, 1800),
)
DEPTH = Gauge("atlas_queue_depth", "Waiting jobs, -1 if Redis unavailable")
CACHE = Counter("atlas_cache", "Search cache outcomes", ["outcome"])
LOG = logging.getLogger("codeatlas.events")


def redact(message: str) -> str:
    message = SECRETS.sub("[redacted]", message)
    return re.sub(
        r"(?i)(authorization|x-api-key|password|token|api_key|secret)\s*[:=]\s*[^\s,]+",
        r"\1=[redacted]",
        message,
    )


class SafeLog(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        if record.name == "codeatlas.events":
            return record.getMessage()
        # Third party loggers can emit URLs, repository content and exception arguments.
        return json.dumps(
            {"logger": record.name, "level": record.levelname, "detail": "[redacted]"}
        )


def configure_logs() -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(SafeLog())
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(logging.WARNING)
    LOG.setLevel(logging.INFO)
    for name in (
        "uvicorn",
        "uvicorn.error",
        "uvicorn.access",
        "rq.worker",
        "rq",
        "mcp",
    ):
        target = logging.getLogger(name)
        target.handlers = []
        target.propagate = True
        target.setLevel(logging.WARNING)


def event(operation: str, status: str, elapsed: float) -> None:
    LOG.info(
        json.dumps(
            dict(
                request_id=REQUEST.get(),
                operation=operation,
                status=status,
                ms=round(elapsed * 1000, 2),
                timestamp=time.time(),
            )
        )
    )


def operation(path: str) -> str:
    if path.startswith("/mcp"):
        return "mcp"
    if not path.startswith("/v1/"):
        return "other"
    last = path.rsplit("/", 1)[-1]
    return (
        last
        if last
        in {
            "search",
            "context",
            "query",
            "graph",
            "workspace",
            "status",
            "ingest",
            "sync",
            "reindex",
            "stream",
            "branches",
        }
        else "repositories"
    )


class Boundary:
    """One event loop per deployment. Fixed window quotas, never trust forwarding headers."""

    def __init__(self, app: ASGIApp, core: Any) -> None:
        self.app = app
        self.core = core
        self.limit = int(os.getenv("ATLAS_RATE_PER_MINUTE", "180"))
        self.window = -1
        self.counts: dict[str, int] = {}

    def allowed(self, scope: Scope) -> bool:
        minute = int(time.monotonic() // 60)
        if self.window != minute:
            self.counts.clear()
            self.window = minute
        peer = (scope.get("client") or ("local",))[0]
        key = Headers(scope=scope).get("x-api-key", "")
        from codeatlas.api.contracts import Failure

        try:
            self.core.registry.authenticate(key)
            import hashlib

            bucket = hashlib.sha256(key.encode()).hexdigest()
        except Failure:
            bucket = str(peer)
        if len(self.counts) >= 4096 and bucket not in self.counts:
            return False
        self.counts[bucket] = self.counts.get(bucket, 0) + 1
        return self.counts[bucket] <= self.limit

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        start = time.monotonic()
        op = operation(scope["path"])
        status = "500"
        rid = uuid4().hex
        ctx = REQUEST.set(rid)
        started = False

        async def output(message: Message) -> None:
            nonlocal status, started
            if message["type"] == "http.response.start":
                started = True
                status = str(message["status"])
                message.setdefault("headers", []).extend(
                    [
                        (b"x-request-id", rid.encode()),
                        (b"x-content-type-options", b"nosniff"),
                        (b"x-frame-options", b"DENY"),
                        (b"referrer-policy", b"no-referrer"),
                    ]
                )
                if op != "other":
                    message["headers"].append((b"cache-control", b"no-store"))
            await send(message)

        async def reject(code: int, reason: str) -> None:
            headers = (
                {"Retry-After": str(60 - int(time.monotonic()) % 60)}
                if code == 429
                else None
            )
            await JSONResponse(
                {"version": "v1", "error": reason}, status_code=code, headers=headers
            )(scope, receive, output)

        try:
            if op != "other" and not self.allowed(scope):
                await reject(429, "rate_limited")
                return
            if scope["method"] in {"POST", "PUT", "PATCH", "DELETE"}:
                size = Headers(scope=scope).get("content-length", "0")
                if not size.isdecimal() or len(size) > 8 or int(size) > 65536:
                    await reject(413, "request_too_large")
                    return
                body = bytearray()
                while True:
                    part = await receive()
                    if part["type"] == "http.disconnect":
                        return
                    body.extend(part.get("body", b""))
                    if len(body) > 65536:
                        await reject(413, "request_too_large")
                        return
                    if not part.get("more_body"):
                        break
                replayed = False

                async def replay() -> Message:
                    nonlocal replayed
                    if replayed:
                        return await receive()
                    replayed = True
                    return {
                        "type": "http.request",
                        "body": bytes(body),
                        "more_body": False,
                    }

                await self.app(scope, replay, output)
            else:
                await self.app(scope, receive, output)
        except Exception:
            status = "500"
            if started:
                raise
            await reject(500, "internal_error")
        finally:
            elapsed = time.monotonic() - start
            HTTP.labels(op, status).observe(elapsed)
            if int(status) >= 400:
                ERRORS.labels(status).inc()
            event(op, status, elapsed)
            REQUEST.reset(ctx)
