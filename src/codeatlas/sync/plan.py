"""Content keys are independent of file paths and commit-specific citations."""

import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from langchain_core.documents import Document
from pydantic import BaseModel

from codeatlas.chunking.strategies import CodeChunker, expand
from codeatlas.embeddings.providers import Provider
from codeatlas.graph.build import Facts, Graph, build, digest, extract
from codeatlas.ingestion.models import Report, Repository
from codeatlas.ingestion.pipeline import SnapshotLoader
from codeatlas.ingestion.snapshot import Entries, git_command
from codeatlas.retrieval.engines import tokens


class Artifact(BaseModel):
    source: str | None = None
    facts: Facts
    chunks: list[Document]


class Manifest(BaseModel):
    repo: Repository
    config: str
    paths: dict[str, str] = {}
    artifacts: dict[str, Artifact] = {}
    vectors: dict[str, list[float]] = {}


@dataclass
class Stage:
    manifest: Manifest
    graph: Graph
    documents: list[Document]
    changes: list[list[str]]
    parsed: int
    embedded: int
    reused: int


def changes(
    before: Manifest | None, after: Manifest, root: Path | None
) -> list[list[str]]:
    old = before.paths if before else {}
    new = after.paths
    result = []
    modified = {p for p in set(old) & set(new) if old[p] != new[p]}
    removed = set(old) - set(new)
    added = set(new) - set(old)
    if root and before:
        cmd, env = git_command(root)
        diff = subprocess.run(
            [
                *cmd,
                "diff",
                "--no-ext-diff",
                "--no-textconv",
                "--name-status",
                "-z",
                "-M",
                before.repo.commit,
                after.repo.commit,
                "--",
            ],
            capture_output=True,
            timeout=30,
            env=env,
        )
        if diff.returncode == 0:
            parts = iter(diff.stdout.decode().split("\0")[:-1])
            for status in parts:
                path = next(parts)
                if status == "M" and path in modified:
                    result.append(["M", path])
                    modified.remove(path)
                elif status == "A" and path in added:
                    result.append(["A", path])
                    added.remove(path)
                elif status == "D" and path in removed:
                    result.append(["D", path])
                    removed.remove(path)
                if status.startswith("R"):
                    dst = next(parts)
                    if path in removed and dst in added:
                        removed.remove(path)
                        added.remove(dst)
                        result.append(["R", path, dst])
    # Reconcile filtered manifests, including .gitignore changes, archives and shallow histories.
    by_key: dict[str, list[str]] = {}
    for path in sorted(added):
        by_key.setdefault(new[path], []).append(path)
    for path in sorted(removed):
        candidates = by_key.get(old[path])
        if candidates:
            dst = candidates.pop()
            added.remove(dst)
            result.append(["R", path, dst])
        else:
            result.append(["D", path])
    result.extend(["A", path] for path in sorted(added))
    result.extend(["M", path] for path in modified)
    return sorted(result)


def configuration(provider: Provider, chunker: CodeChunker) -> str:
    return digest(
        "sync-v3-secret-policy",
        provider.namespace,
        chunker.strategy,
        chunker.size,
        chunker.stride,
    )


def prepare(
    repo: Repository,
    entries: Entries,
    provider: Provider,
    chunker: CodeChunker,
    previous: Manifest | None = None,
    root: Path | None = None,
    progress: Callable[[str], None] = lambda _: None,
) -> Stage:
    if previous and previous.repo.identity != repo.identity:
        raise PermissionError("different repository")
    state = Manifest(repo=repo, config=configuration(provider, chunker))
    cache = previous if previous and previous.config == state.config else None
    docs = []
    facts = {}
    pending: dict[str, str] = {}
    parsed = reused = 0
    progress("parse")
    for doc in SnapshotLoader(entries, Report(repository=repo)).lazy_load():
        m = doc.metadata
        path = m["path"]
        key = digest(m["sha256"], m["language"])
        state.paths[path] = key
        artifact = state.artifacts.get(key) or (
            cache.artifacts.get(key) if cache else None
        )
        if artifact is None:
            parsed += 1
            syntax = extract(doc.page_content.encode(), m["language"])
            chunks = chunker.split(doc, syntax.symbols)
            for child in chunks:
                meta = child.metadata
                meta["bm25_terms"] = tokens(child.page_content)
                if "parent_start_byte" in meta:
                    context = expand(child, doc).page_content
                    if len(context.encode()) <= 16384:
                        meta["context"] = context
                    else:
                        meta["oversized_parent"] = True
                meta.pop("path", None)
            artifact = Artifact(source=doc.page_content, facts=syntax, chunks=chunks)
        state.artifacts[key] = artifact
        facts[path] = artifact.facts
        for chunk in artifact.chunks:
            vector = digest(state.config, chunk.page_content)
            if cache and vector in cache.vectors:
                state.vectors[vector] = cache.vectors[vector]
                reused += 1
            else:
                pending[vector] = chunk.page_content
            docs.append(
                Document(
                    page_content=chunk.page_content,
                    metadata=dict(
                        chunk.metadata,
                        path=path,
                        repository=repo.identity,
                        commit=repo.commit,
                        branch=repo.branch,
                        vector_key=vector,
                    ),
                )
            )
    progress("resolve")
    graph = build(repo, entries, facts)
    progress("embed")
    if pending:
        from itertools import batched

        for group in batched(pending, 64):
            progress("embed")
            state.vectors.update(
                zip(
                    group,
                    provider.embed_documents([pending[x] for x in group]),
                    strict=True,
                )
            )
    return Stage(
        state, graph, docs, changes(previous, state, root), parsed, len(pending), reused
    )
