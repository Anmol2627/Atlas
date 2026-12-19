"""GitHub pushes are invalidation signals. Never trust a payload URL or run a checkout."""

import hmac
import json
import os
import re

from fastapi import FastAPI, HTTPException, Request
from starlette.concurrency import run_in_threadpool

from codeatlas.ingestion.snapshot import github

from .jobs import submit

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


@app.post("/webhooks/github", status_code=202)
async def push(request: Request) -> dict[str, str]:
    secret = os.getenv("GITHUB_WEBHOOK_SECRET")
    allowed = os.getenv("ATLAS_WEBHOOK_REPOSITORY")
    if not secret or not allowed:
        raise HTTPException(503, "Webhook disabled")
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > 2_000_000:
            raise HTTPException(413)
        body.extend(chunk)
    expected = "sha256=" + hmac.digest(secret.encode(), body, "sha256").hex()
    if not hmac.compare_digest(
        expected.encode(), request.headers.get("x-hub-signature-256", "").encode()
    ):
        raise HTTPException(403)
    if request.headers.get("x-github-event") != "push":
        return {"status": "ignored"}
    delivery = request.headers.get("x-github-delivery", "")
    if not re.fullmatch("[a-zA-Z0-9-]{1,100}", delivery):
        raise HTTPException(400, "Invalid delivery")
    try:
        data = json.loads(body)
        repo = data["repository"]
        if (
            repo["full_name"].lower() != github(allowed).lower()
            or repo["private"] is not False
        ):
            raise HTTPException(403)
        if data.get("deleted") or data["ref"] != "refs/heads/" + repo["default_branch"]:
            return {"status": "ignored"}
        if not re.fullmatch("[0-9a-f]{40}", data["after"]):
            raise ValueError
    except (KeyError, TypeError, AttributeError, ValueError) as exc:
        raise HTTPException(400, "Invalid payload") from exc
    return {"job": await run_in_threadpool(submit, allowed, delivery)}
