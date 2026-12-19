"""RQ entry points. Only a configured webhook repository can enqueue remotely."""

import os
from collections.abc import Callable, Iterator
from contextlib import closing, contextmanager
from pathlib import Path
from time import monotonic
from typing import Any
from uuid import uuid4

from neo4j import GraphDatabase
from redis import Redis
from rq import Queue, Retry, get_current_job
from rq.serializers import JSONSerializer

from codeatlas.chunking.strategies import CodeChunker
from codeatlas.embeddings import MODEL, REVISION
from codeatlas.embeddings.providers import Provider
from codeatlas.ops import INDEX, REQUEST, event
from codeatlas.retrieval import connect

from .index import Index, identity, writer


def required(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise ValueError(f"Set {name}")
    return value


def queue() -> Queue:
    return Queue(
        os.getenv("ATLAS_QUEUE", "codeatlas"),
        connection=Redis.from_url(os.getenv("REDIS_URL", "redis://127.0.0.1:6379/0")),
        serializer=JSONSerializer,
    )


@contextmanager
def service() -> Iterator[Index]:
    with (
        closing(connect()) as vectors,
        GraphDatabase.driver(
            os.getenv("NEO4J_URI", "bolt://127.0.0.1:7687"),
            auth=("neo4j", required("NEO4J_PASSWORD")),
            connection_timeout=5,
            connection_acquisition_timeout=5,
        ) as driver,
    ):
        yield Index(required("CODEATLAS_DATABASE_URL"), vectors, driver)


def execute(
    source: str,
    full: bool = False,
    progress: Callable[[str], None] = lambda _: None,
    job_id: str | None = None,
    branch: str | None = None,
    revision: str | None = None,
) -> dict[str, Any]:
    from transformers import AutoTokenizer

    provider = Provider(
        os.getenv("ATLAS_MODEL", "mini"), batch=int(os.getenv("ATLAS_BATCH", "4"))
    )
    tokenizer = AutoTokenizer.from_pretrained(MODEL, revision=REVISION)
    splitter = CodeChunker(os.getenv("ATLAS_STRATEGY", "ast"), tokenizer)
    with service() as index:
        return index.sync(
            source,
            provider,
            splitter,
            full=full,
            progress=progress,
            job_id=job_id,
            branch=branch,
            revision=revision,
        )


class Cancelled(Exception):
    pass


def run_job(
    source: str, full: bool, branch: str | None = None, revision: str | None = None
) -> dict[str, Any]:
    job = get_current_job()
    if job is None:
        raise RuntimeError("expected RQ worker")

    def progress(stage: str) -> None:
        if job.connection.exists("atlas:stop:" + job.id):
            raise Cancelled
        job.meta["stage"] = stage
        job.save_meta()  # type: ignore[no-untyped-call]

    start = monotonic()
    ctx = REQUEST.set(job.meta.get("request_id") or job.id)
    outcome = "failed"
    try:
        progress("loading")
        result = (
            execute(source, full, progress, job.id, branch, revision)
            if branch or revision
            else execute(source, full, progress, job.id)
        )
        outcome = "success"
    except Cancelled:
        result = {"status": "cancelled"}
        outcome = "cancelled"
    finally:
        elapsed = monotonic() - start
        INDEX.labels(outcome).observe(elapsed)
        event("index", outcome, elapsed)
        REQUEST.reset(ctx)
    job.meta["stage"] = result["status"]
    job.save_meta()  # type: ignore[no-untyped-call]
    return result


def submit(
    source: str,
    delivery: str | None = None,
    full: bool = False,
    *,
    branch: str | None = None,
    revision: str | None = None,
) -> str:
    if "://" not in source:
        source = str(Path(source).resolve())
    key = identity(source)
    delivery = delivery or uuid4().hex
    q = queue()
    # Keep webhook acknowledgements independent of long-running builds.
    with writer(required("CODEATLAS_DATABASE_URL"), "delivery:" + key) as db:
        row = db.execute(
            "SELECT id,submitted FROM atlas_jobs WHERE repo=%s AND delivery=%s",
            (key, delivery),
        ).fetchone()
        jid = row[0] if row else uuid4().hex
        if row and row[1]:
            return str(jid)
        if not row:
            db.execute(
                "INSERT INTO atlas_jobs(id,repo,delivery) VALUES (%s,%s,%s)",
                (jid, key, delivery),
            )
        db.execute(
            "INSERT INTO atlas_requests(id) VALUES (%s) ON CONFLICT DO NOTHING", (jid,)
        )
        if not q.fetch_job(jid):
            q.enqueue_call(
                run_job,
                args=(source, full, branch, revision),
                job_id=jid,
                timeout=1800,
                retry=Retry(max=2),
                result_ttl=86400,
                failure_ttl=86400,
                meta={"stage": "queued", "request_id": REQUEST.get()},
            )
        db.execute("UPDATE atlas_jobs SET submitted=true WHERE id=%s", (jid,))
        return str(jid)


def inspect_job(jid: str, cancel: bool = False) -> dict[str, Any]:
    q = queue()
    job = q.fetch_job(jid)
    if not job:
        raise ValueError("job missing or expired")
    if cancel:
        q.connection.setex("atlas:stop:" + jid, 86400, "1")
        if job.is_queued:
            job.cancel()
    return dict(
        id=jid,
        status=job.get_status(),
        stage=job.meta.get("stage"),
        result=job.return_value(),
    )


def forget(jid: str) -> None:
    q = queue()
    job = q.fetch_job(jid)
    if job:
        job.delete()
    q.connection.delete("atlas:stop:" + jid)
