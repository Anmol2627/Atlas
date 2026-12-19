"""Opt-in, authenticated, short-lived result cache. Only call inside a published read."""

import hashlib
import hmac
import json
import os
from functools import lru_cache

from redis import Redis
from redis.exceptions import RedisError

from codeatlas.embeddings.providers import SPECS
from codeatlas.ops import CACHE

from .contracts import Result, Search


@lru_cache(maxsize=1)
def client() -> Redis:
    return Redis.from_url(
        os.environ["REDIS_URL"], socket_timeout=0.4, socket_connect_timeout=0.4
    )


def address(repo: str, alias: str, sha: str, collection: str, query: Search) -> str:
    model = os.getenv("ATLAS_MODEL", "mini")
    scope = [
        "search-v1",
        repo,
        alias,
        sha,
        collection,
        repr(SPECS[model]),
        os.getenv("ATLAS_STRATEGY", "ast"),
        query.model_dump(),
    ]
    return (
        "atlas:read:"
        + hashlib.sha256(json.dumps(scope, sort_keys=True).encode()).hexdigest()
    )


def sign(key: str, data: bytes) -> bytes:
    return hmac.digest(
        os.environ["ATLAS_CACHE_SECRET"].encode(), key.encode() + data, "sha256"
    )


def enabled() -> bool:
    return (
        bool(os.getenv("REDIS_URL")) and len(os.getenv("ATLAS_CACHE_SECRET", "")) >= 32
    )


def get(key: str, alias: str, sha: str) -> Result | None:
    if not enabled():
        CACHE.labels("disabled").inc()
        return None
    try:
        raw = client().get(key)
        if (
            isinstance(raw, bytes)
            and len(raw) <= 32800
            and hmac.compare_digest(raw[:32], sign(key, raw[32:]))
        ):
            result = Result.model_validate_json(raw[32:])
            if result.repository == alias and result.commit == sha:
                CACHE.labels("hit").inc()
                return result
        CACHE.labels("miss").inc()
    except (RedisError, ValueError):
        CACHE.labels("error").inc()
    return None


def put(key: str, result: Result) -> None:
    if not enabled():
        return
    data = result.model_dump_json().encode()
    if len(data) > 32768:
        return
    try:
        client().setex(key, 60, sign(key, data) + data)
    except RedisError:
        CACHE.labels("error").inc()
