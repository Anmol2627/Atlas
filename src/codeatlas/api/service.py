"""Protocol-independent repository operations. Credentials and aliases are checked here."""

import asyncio
import os
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from threading import BoundedSemaphore

import psycopg
import tiktoken

from codeatlas.graph.store import Store
from codeatlas.ingestion.models import Repository
from codeatlas.retrieval.adaptive import RULES, Adaptive, GraphRetriever, Plan, route
from codeatlas.retrieval.engines import Dense, Filters, Hybrid, Lexical, fuse, scroll
from codeatlas.retrieval.optimized import configured, open_store
from codeatlas.sync import jobs
from codeatlas.sync.index import identity
from codeatlas.sync.plan import Manifest

from .access import Registry
from .contracts import (
    Failure,
    FileQuery,
    GraphQuery,
    Item,
    Question,
    Result,
    Search,
    Status,
)

MAX_RESULT = 32768
POOL = ThreadPoolExecutor(max_workers=4)
SLOTS = BoundedSemaphore(8)
model = lru_cache(maxsize=1)(configured)


def safe_page(
    alias: str, sha: str, items: list[Item], offset: int, limit: int
) -> Result:
    return Result(
        repository=alias,
        commit=sha,
        items=items[offset : offset + limit],
        next_offset=offset + limit if len(items) > offset + limit else None,
    )


def graph_page(
    store: Store, query: GraphQuery, alias: str, sha: str, manifest: Manifest
) -> Result:
    target = (
        manifest.repo.identity
        if query.mode == "members" and query.target == "."
        else query.target
    )
    rows = store.query(query.mode, target, depth=query.depth, limit=100)
    items = []
    for row in rows:
        n = row["node"]
        path = n["path"]
        if n["scope"] != store.key or n["commit"] != sha or path not in manifest.paths:
            continue
        start, end = n["line"], n["end"]
        if n["kind"] == "File":
            body = manifest.artifacts[manifest.paths[path]].source
            if body is None:
                raise Failure(409, "resync_required")
            start, end = 1, 1 + body[:-1].count("\n")
        items.append(
            Item(
                path=path,
                start=start,
                end=end,
                kind=n["kind"],
                uid=n["uid"],
                symbol=n["name"],
                relationship=row.get("relationship"),
                depth=row.get("depth"),
                inferred=row.get("inferred"),
                via=row.get("via"),
            )
        )
    return safe_page(alias, sha, items, query.offset, query.limit)


type Read = Search | FileQuery | GraphQuery | Question


class Service:
    def __init__(self, registry: Registry, timeout: float = 45):
        self.registry, self.timeout = registry, timeout

    def manage(
        self, token: str, alias: str, action: str, job_id: str | None = None
    ) -> Status:
        source = self.registry.authorize(
            token,
            alias,
            "admin"
            if action == "delete"
            else "read"
            if action == "status"
            else "write",
        )
        key = identity(source)
        if action == "delete":
            with jobs.service() as index:
                index.delete(source, jobs.forget)
            return Status(repository=alias, status="deleted")
        if action in ("ingest", "reindex"):
            jid = jobs.submit(source, full=action == "reindex")
            return Status(repository=alias, status="queued", job_id=jid)
        if action != "status":
            raise Failure(400, "invalid_operation")
        with psycopg.connect(
            jobs.required("CODEATLAS_DATABASE_URL"), connect_timeout=5
        ) as db:
            tables = db.execute("SELECT to_regclass('atlas_heads')").fetchone()
            if not tables or not tables[0]:
                if job_id:
                    raise Failure(404, "unknown_job")
                return Status(repository=alias, status="unindexed")
            row = db.execute(
                "SELECT sha FROM atlas_heads WHERE repo=%s", (key,)
            ).fetchone()
            sha = row[0] if row else None
            if job_id:
                if not db.execute(
                    "SELECT 1 FROM atlas_jobs WHERE repo=%s AND id=%s", (key, job_id)
                ).fetchone():
                    raise Failure(404, "unknown_job")
                try:
                    info = jobs.inspect_job(job_id)
                except ValueError:
                    raise Failure(404, "expired_job") from None
                return Status(
                    repository=alias,
                    status=info["status"],
                    commit=sha,
                    job_id=job_id,
                    stage=info["stage"],
                )
            return Status(
                repository=alias, status="published" if sha else "unindexed", commit=sha
            )

    def ready(self) -> bool:
        if not self.registry.grants:
            return False
        with jobs.service() as index:
            index.driver.verify_connectivity()
            index.vectors.get_collections()
            with psycopg.connect(index.dsn, connect_timeout=5) as db:
                db.execute("SELECT 1")
            return bool(jobs.queue().connection.ping())

    async def read(self, token: str, alias: str, query: Read) -> Result:
        source = self.registry.authorize(token, alias)
        if not SLOTS.acquire(blocking=False):
            raise Failure(503, "busy")
        future = POOL.submit(self._read, identity(source), alias, query)
        future.add_done_callback(lambda _: SLOTS.release())
        try:
            result = await asyncio.wait_for(
                asyncio.wrap_future(future), timeout=self.timeout
            )
        except TimeoutError:
            raise Failure(504, "read_timeout") from None
        except Failure:
            raise
        except Exception:
            raise Failure(503, "backend_unavailable") from None
        if len(result.model_dump_json().encode()) > MAX_RESULT:
            raise Failure(413, "reduce_page_or_range")
        return result

    def _read(self, key: str, alias: str, query: Read) -> Result:
        dsn = jobs.required("CODEATLAS_DATABASE_URL")
        with psycopg.connect(dsn, connect_timeout=5) as db:
            db.execute("SET LOCAL statement_timeout='10s'")
            tables = db.execute("SELECT to_regclass('atlas_heads')").fetchone()
            if not tables or not tables[0]:
                raise Failure(404, "unpublished")
            sql = (
                "SELECT sha,collection,manifest FROM atlas_heads WHERE repo=%s FOR SHARE"
                if isinstance(query, (FileQuery, GraphQuery))
                else "SELECT sha,collection,NULL FROM atlas_heads WHERE repo=%s FOR SHARE"
            )
            row = db.execute(sql, (key,)).fetchone()
            if not row:
                raise Failure(404, "unpublished")
            sha, name, raw = row
            if query.commit and query.commit != sha:
                raise Failure(409, "commit_changed")
            if isinstance(query, (FileQuery, GraphQuery)):
                manifest = Manifest.model_validate_json(bytes(raw))
                if manifest.repo.identity != key or manifest.repo.commit != sha:
                    raise Failure(409, "inconsistent_snapshot")
                if isinstance(query, FileQuery):
                    if query.path not in manifest.paths:
                        raise Failure(404, "unknown_file")
                    text = manifest.artifacts[manifest.paths[query.path]].source
                    if text is None:
                        raise Failure(409, "resync_required")
                    lines = text.split("\n")
                    if lines[-1] == "":
                        lines.pop()
                    if query.end > len(lines):
                        raise Failure(422, "invalid_range")
                    code = "\n".join(lines[query.start - 1 : query.end])
                    if query.end < len(lines) or text.endswith("\n"):
                        code += "\n"
                    return Result(
                        repository=alias,
                        commit=sha,
                        items=[
                            Item(
                                path=query.path,
                                start=query.start,
                                end=query.end,
                                text=code,
                            )
                        ],
                    )
                with jobs.service() as index:
                    return graph_page(
                        Store(index.driver, manifest.repo), query, alias, sha, manifest
                    )
            filters = Filters(
                repository=key,
                commit=sha,
                path=query.path if isinstance(query, Search) else None,
                language=query.language if isinstance(query, Search) else None,
            )
            with jobs.service() as index:
                docs = list(scroll(index.vectors, name, filters))
                mode = query.mode if isinstance(query, Search) else "hybrid"
                if mode in ("sparse", "exact"):
                    hits = Lexical(
                        docs, "symbol" if mode == "exact" else "bm25"
                    ).search(query.query, 100, filters)
                else:
                    dense = Dense(open_store(index.vectors, model(), name))
                    hybrid = Hybrid(dense, Lexical(docs), 100, 100)
                    if isinstance(query, Search):
                        hits = (dense if mode == "dense" else hybrid).search(
                            query.query, 100, filters
                        )
                        if mode == "graph":
                            plan = route(query.query)
                            if plan.modes[0] not in RULES:
                                plan = Plan(
                                    query.query,
                                    ("callers", "callees", "dependencies"),
                                    (query.query,),
                                )
                            graph = GraphRetriever(
                                Store(
                                    index.driver,
                                    Repository(identity=key, commit=sha, branch=None),
                                ),
                                docs,
                                filters,
                            )
                            hits = fuse(
                                {
                                    "hybrid": hits,
                                    "graph": graph.expand(plan, hits, 100),
                                },
                                100,
                                filters=filters,
                            )
                if isinstance(query, Search):
                    items = [
                        Item(
                            path=h.document.metadata["path"],
                            start=h.document.metadata["start"],
                            end=h.document.metadata["end"],
                            text=h.document.page_content,
                            symbol=h.document.metadata.get("symbol"),
                            score=h.score,
                        )
                        for h in hits
                    ]
                    return safe_page(alias, sha, items[:100], query.offset, query.limit)
                repo = Repository(identity=key, commit=sha, branch=None)
                graph = GraphRetriever(Store(index.driver, repo), docs, filters)
                outcome = Adaptive(hybrid, docs, filters, graph).run(
                    query.query,
                    tiktoken.get_encoding(
                        os.getenv("ATLAS_CONTEXT_ENCODING", "cl100k_base")
                    ),
                    budget=query.budget,
                )
        from codeatlas.generation.grounded import ABSTAIN, LangChainChat, grounded

        answer = None if outcome.sufficient else ABSTAIN
        if query.generate and outcome.sufficient:
            if os.getenv("ATLAS_ALLOW_GENERATION") != "true" or not os.getenv(
                "LLM_MODEL"
            ):
                raise Failure(409, "generation_disabled")
            answer = "\n".join(grounded(LangChainChat(), query.query, outcome.evidence))
        return Result(
            repository=alias,
            commit=sha,
            items=[
                Item(
                    path=c.path,
                    start=c.start,
                    end=c.end,
                    score=outcome.ranking.items[c.rank - 1].hit.score,
                )
                for c in outcome.evidence.citations
            ],
            answer=answer,
            sufficient=outcome.sufficient,
            evidence=outcome.evidence,
        )
