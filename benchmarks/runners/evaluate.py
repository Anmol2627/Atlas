"""Run locally, one repository per isolated Qdrant client and Neo4j scope."""

import json
import os
import platform
import random
import sys
from hashlib import sha256
from pathlib import Path
from time import perf_counter

import psutil
import tiktoken
import torch
from dotenv import load_dotenv
from langchain_huggingface import HuggingFaceEmbeddings
from neo4j import GraphDatabase
from qdrant_client import QdrantClient
from sources import CFG, DATA, PINS, ROOT, encode, sources
from transformers import AutoTokenizer

from atlas.chunking.strategies import CodeChunker
from atlas.embeddings import MODEL, REVISION
from atlas.embeddings.providers import Provider
from atlas.graph.build import build
from atlas.graph.store import Store
from atlas.ingestion.models import Report, Repository
from atlas.ingestion.pipeline import SnapshotLoader
from atlas.retrieval.adaptive import Adaptive, GraphRetriever, route
from atlas.retrieval.context import assemble
from atlas.retrieval.engines import Dense, Filters, Hybrid, Lexical
from atlas.retrieval.optimized import open_store
from atlas.retrieval.rerank import BGE, rank
from atlas.retrieval.rerank import REVISION as RERANK

OUT = Path(os.getenv("ATLAS_RESULTS", "benchmarks/results/v1"))
QUESTIONS = DATA / "questions.jsonl"


def measure(hits, ms, files, repo, tok):
    docs = [h.document for h in hits]
    paths = list(dict.fromkeys(d.metadata["path"] for d in docs))
    context = assemble(docs[:10], CFG["budget"], tok)
    checks = []
    for c in context.citations:
        raw = files[c.path].encode()
        a, b = c.start_byte, c.end_byte
        valid = (
            repo.identity == c.repository
            and repo.commit == c.commit
            and 0 <= a < b <= len(raw)
            and c.start == 1 + raw[:a].count(b"\n")
            and c.end == 1 + raw[: b - 1].count(b"\n")
            and c.label + "\n" + raw[a:b].decode() in context.text
        )
        checks.append([c.path, c.start, c.end, a, b, valid])
    return dict(
        paths=paths,
        ms=ms,
        tokens=context.tokens,
        citations=checks,
        graph=sum("graph" in h.trace for h in hits),
    )


def trial(slug, pin, rows, provider, tokenizer, tok, driver, reranker):
    _, files = sources(slug, pin)
    repo = Repository(
        identity="benchmark:v1:" + slug, branch=None, commit=pin["commit"]
    )
    entries = {p: s.encode() for p, s in files.items()}
    docs = list(SnapshotLoader(entries, Report(repository=repo)).lazy_load())
    if {d.metadata["path"] for d in docs} != set(files):
        raise ValueError("inconsistent scope")
    for doc in docs:
        doc.metadata.update(repository=repo.identity, commit=repo.commit)
    filters = Filters(repository=repo.identity, commit=repo.commit)
    db = QdrantClient(":memory:")
    engines = {}
    counts = {}
    for strategy in ["fixed", "ast"]:
        chunker = CodeChunker(strategy, tokenizer)
        chunks = [c for d in docs for c in chunker.split(d)]
        counts[strategy] = len(chunks)
        store = open_store(db, provider)
        store.add_documents(chunks, ids=[f"{i:032x}" for i in range(len(chunks))])
        engines[strategy] = Dense(store)
        print(slug, strategy, len(chunks), flush=True)
    hybrid = Hybrid(engines["ast"], Lexical(chunks))
    engines["hybrid"] = hybrid
    graph = Store(driver, repo)
    graph.save(build(repo, entries))
    adaptive = Adaptive(hybrid, chunks, filters, GraphRetriever(graph, chunks, filters))
    k = CFG["candidates"]
    hybrid.search("warmup", k, filters)
    reranker.score("warmup", chunks[:4])
    result = []
    for item in rows:
        q = item["query"]
        scores = {}
        for name, engine in engines.items():
            start = perf_counter()
            hits = engine.search(q, k, filters)
            scores[name] = measure(
                hits, (perf_counter() - start) * 1000, files, repo, tok
            )
        start = perf_counter()
        ranking = rank(q, hits, reranker)
        elapsed = scores["hybrid"]["ms"] + (perf_counter() - start) * 1000
        if ranking.fallback:
            raise RuntimeError(ranking.fallback)
        scores["rerank"] = measure(
            [x.hit for x in ranking.items], elapsed, files, repo, tok
        )
        start = perf_counter()
        hits, error = adaptive.retrieve(route(q), k)
        elapsed = (perf_counter() - start) * 1000
        if error:
            raise RuntimeError(error)
        scores["adaptive"] = measure(hits, elapsed, files, repo, tok)
        result.append(dict(id=item["id"], arms=scores))
        if len(result) % 10 == 0:
            print(slug, len(result), flush=True)
    db.close()
    mem = psutil.Process().memory_info()
    return dict(
        repo=slug,
        source=pin,
        questions_sha256=sha256(QUESTIONS.read_bytes()).hexdigest(),
        config_sha256=sha256((ROOT / "configs/release.toml").read_bytes()).hexdigest(),
        chunks=counts,
        python=platform.python_version(),
        os=platform.platform(),
        cpu=platform.processor(),
        ram=psutil.virtual_memory().total,
        torch=torch.__version__,
        device=torch.cuda.get_device_name() if torch.cuda.is_available() else "cpu",
        model=REVISION,
        rerank=RERANK,
        peak_mib=getattr(mem, "peak_wset", mem.rss) / 2**20,
        gpu_peak_mib=torch.cuda.max_memory_allocated() / 2**20,
        rows=result,
    )


def main():
    load_dotenv()
    OUT.mkdir(parents=True, exist_ok=True)
    random.seed(CFG["seed"])
    torch.manual_seed(CFG["seed"])
    torch.set_num_threads(2)
    if CFG["model"] != "mini":
        raise ValueError("frozen MiniLM comparison")
    device = "cuda" if torch.cuda.is_available() else "cpu"
    encoder = HuggingFaceEmbeddings(
        model_name=MODEL,
        model_kwargs={
            "revision": REVISION,
            "device": device,
            "model_kwargs": {"use_safetensors": True},
        },
        encode_kwargs={"normalize_embeddings": True},
    )
    provider = Provider("mini", batch=32, backend=encoder)
    tokenizer = AutoTokenizer.from_pretrained(MODEL, revision=REVISION)
    tok = tiktoken.get_encoding("cl100k_base")
    reranker = BGE()
    pins = json.loads(PINS.read_bytes())
    questions = list(map(json.loads, QUESTIONS.read_bytes().splitlines()))
    with GraphDatabase.driver(
        os.environ["NEO4J_URI"], auth=("neo4j", os.environ["NEO4J_PASSWORD"])
    ) as driver:
        for slug in sys.argv[1:] or CFG["test"]:
            rows = [r for r in questions if r["repo"] == slug]
            result = trial(
                slug, pins[slug], rows, provider, tokenizer, tok, driver, reranker
            )
            (OUT / (slug.replace("/", "-") + ".json")).write_bytes(encode(result))


if __name__ == "__main__":
    main()
