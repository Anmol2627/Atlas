"""PostgreSQL is the publication boundary for managed repository versions."""

import re
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from itertools import batched
from pathlib import Path
from typing import Any
from uuid import uuid4

import psycopg
from neo4j import Driver, Query
from qdrant_client import QdrantClient, models

from codeatlas.chunking.strategies import CodeChunker
from codeatlas.embeddings.providers import Provider
from codeatlas.graph.build import digest
from codeatlas.graph.store import Store
from codeatlas.ingestion.snapshot import github, snapshot

from .plan import Manifest, configuration, prepare

type DB = psycopg.Connection[tuple[Any, ...]]


def identity(source: str) -> str:
    if "://" in source:
        return "https://github.com/" + github(source).lower()
    return Path(source).resolve().as_uri()


def setup(db: DB) -> None:
    db.execute(
        "CREATE TABLE IF NOT EXISTS atlas_migrations(version integer PRIMARY KEY,applied timestamptz NOT NULL DEFAULT now())"
    )
    versions = {r[0] for r in db.execute("SELECT version FROM atlas_migrations")}
    if versions - {1, 2}:
        raise RuntimeError("unsupported schema")
    if 1 not in versions:
        initial(db)
        db.execute("INSERT INTO atlas_migrations(version) VALUES (1)")
    if 2 not in versions:
        db.execute("CREATE INDEX IF NOT EXISTS atlas_jobs_repo ON atlas_jobs(repo)")
        db.execute(
            "CREATE INDEX IF NOT EXISTS atlas_versions_repo ON atlas_versions(repo)"
        )
        db.execute(
            "CREATE INDEX IF NOT EXISTS atlas_history_recent ON atlas_history(repo,published DESC)"
        )
        db.execute("INSERT INTO atlas_migrations(version) VALUES (2)")


def initial(db: DB) -> None:
    db.execute("""CREATE TABLE IF NOT EXISTS atlas_heads(
        repo text PRIMARY KEY, sha text NOT NULL, collection text UNIQUE NOT NULL,
        manifest bytea NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS atlas_versions(
        collection text PRIMARY KEY, repo text NOT NULL, sha text NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS atlas_jobs(
        id text PRIMARY KEY,repo text NOT NULL,delivery text NOT NULL,
        submitted boolean NOT NULL DEFAULT false, UNIQUE(repo,delivery))""")
    db.execute(
        "CREATE TABLE IF NOT EXISTS atlas_history(repo text, sha text, branch text, published timestamptz DEFAULT now(), PRIMARY KEY(repo,sha))"
    )
    db.execute(
        "CREATE TABLE IF NOT EXISTS atlas_requests(id text PRIMARY KEY REFERENCES atlas_jobs(id) ON DELETE CASCADE, queued timestamptz DEFAULT now())"
    )


@contextmanager
def writer(dsn: str, key: str) -> Iterator[DB]:
    with psycopg.connect(dsn, autocommit=True, connect_timeout=5) as db:
        db.execute("SET lock_timeout='30s'")
        db.execute("SELECT pg_advisory_lock(hashtextextended(%s,0))", (key,))
        with db.transaction():
            db.execute("SELECT pg_advisory_xact_lock(588070846)")
            setup(db)
        yield db


@contextmanager
def published(dsn: str, key: str) -> Iterator[tuple[str, str]]:
    # Hold this lock until all source and graph queries are complete.
    with psycopg.connect(dsn, connect_timeout=5) as db:
        row = db.execute(
            "SELECT sha,collection FROM atlas_heads WHERE repo=%s FOR SHARE", (key,)
        ).fetchone()
        if not row:
            raise ValueError("no published snapshot")
        yield row[0], row[1]


class Index:
    def __init__(self, dsn: str, vectors: QdrantClient, driver: Driver):
        self.dsn, self.vectors, self.driver = dsn, vectors, driver

    def collect(self, db: DB, key: str) -> None:
        head = db.execute(
            "SELECT sha,collection FROM atlas_heads WHERE repo=%s", (key,)
        ).fetchone()
        for name, sha in db.execute(
            "SELECT collection,sha FROM atlas_versions WHERE repo=%s", (key,)
        ).fetchall():
            if head and head[1] == name:
                continue
            if not re.fullmatch("p4_[0-9a-f]{24}_[0-9a-f]{16}", name):
                raise ValueError("unexpected managed collection name")
            if self.vectors.collection_exists(name):
                self.vectors.delete_collection(name)
            if not head or head[0] != sha:
                with self.driver.session(database="neo4j") as session:
                    session.run(
                        Query(
                            "MATCH (n:Atlas {scope:$s, repository:$repo}) DETACH DELETE n",
                            timeout=60,
                        ),
                        s=digest(key, sha),
                        repo=key,
                    ).consume()
            db.execute("DELETE FROM atlas_versions WHERE collection=%s", (name,))

    def sync(
        self,
        source: str,
        provider: Provider,
        chunker: CodeChunker,
        *,
        full: bool = False,
        progress: Callable[[str], None] = lambda _: None,
        job_id: str | None = None,
        branch: str | None = None,
        revision: str | None = None,
    ) -> dict[str, Any]:
        key = identity(source)
        with writer(self.dsn, key) as db:
            if (
                job_id
                and not db.execute(
                    "SELECT 1 FROM atlas_jobs WHERE repo=%s AND id=%s", (key, job_id)
                ).fetchone()
            ):
                return {"status": "revoked"}
            self.collect(db, key)
            progress("snapshot")
            repo, entries = (
                snapshot(source, branch, revision)
                if branch or revision
                else snapshot(source)
            )
            if repo.identity != key:
                raise PermissionError("snapshot identity mismatch")
            head = db.execute(
                "SELECT manifest,collection FROM atlas_heads WHERE repo=%s", (key,)
            ).fetchone()
            previous = (
                Manifest.model_validate_json(bytes(head[0]))
                if head and not full
                else None
            )
            if (
                previous
                and previous.repo == repo
                and previous.config == configuration(provider, chunker)
            ):
                return dict(
                    status="unchanged",
                    commit=repo.commit,
                    collection=head[1] if head else None,
                )
            stage = prepare(
                repo,
                entries,
                provider,
                chunker,
                previous,
                None if "://" in source else Path(source),
                progress,
            )
            name = f"p4_{provider.namespace[:24]}_{uuid4().hex[:16]}"
            # Durable intent makes even process termination recoverable.
            db.execute(
                "INSERT INTO atlas_versions VALUES (%s,%s,%s)", (name, key, repo.commit)
            )
            progress("vectors")
            self.vectors.create_collection(
                name,
                vectors_config=models.VectorParams(
                    size=provider.spec.dimension, distance=models.Distance.COSINE
                ),
            )
            for batch in batched(enumerate(stage.documents), 128):
                points = [
                    models.PointStruct(
                        id=i,
                        vector=stage.manifest.vectors[d.metadata["vector_key"]],
                        payload={
                            "page_content": d.page_content,
                            "metadata": d.metadata,
                        },
                    )
                    for i, d in batch
                ]
                self.vectors.upsert(name, points, wait=True)
            if self.vectors.count(name, exact=True).count != len(stage.documents):
                raise RuntimeError("incomplete vector stage")
            progress("graph")
            Store(self.driver, repo).save(stage.graph)
            progress("publish")
            db.execute(
                """WITH published AS (
                  INSERT INTO atlas_history(repo,sha,branch) VALUES (%s,%s,%s)
                  ON CONFLICT(repo,sha) DO UPDATE SET published=now(),branch=EXCLUDED.branch
                ) INSERT INTO atlas_heads VALUES (%s,%s,%s,%s)
             ON CONFLICT(repo) DO UPDATE SET sha=excluded.sha,collection=excluded.collection,manifest=excluded.manifest""",
                (
                    key,
                    repo.commit,
                    repo.branch,
                    key,
                    repo.commit,
                    name,
                    stage.manifest.model_dump_json().encode(),
                ),
            )
            self.collect(db, key)
            return dict(
                status="published",
                repository=key,
                commit=repo.commit,
                collection=name,
                changes=stage.changes,
                parsed=stage.parsed,
                embedded=stage.embedded,
                reused=stage.reused,
                chunks=len(stage.documents),
                errors=stage.graph.errors,
            )

    def delete(self, source: str, remove_job: Callable[[str], None]) -> None:
        key = identity(source)
        with writer(self.dsn, key) as db:
            db.execute(
                "SELECT pg_advisory_lock(hashtextextended(%s,0))", ("delivery:" + key,)
            )
            db.execute("DELETE FROM atlas_heads WHERE repo=%s", (key,))
            db.execute("DELETE FROM atlas_history WHERE repo=%s", (key,))
            self.collect(db, key)
            table = db.execute("SELECT to_regclass('codeatlas_snapshots')").fetchone()
            if table and table[0]:
                db.execute("DELETE FROM codeatlas_snapshots WHERE identity=%s", (key,))
            for row in db.execute(
                "SELECT id FROM atlas_jobs WHERE repo=%s", (key,)
            ).fetchall():
                remove_job(row[0])
            db.execute("DELETE FROM atlas_jobs WHERE repo=%s", (key,))
