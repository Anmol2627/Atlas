"""Local CLI. Grants come from trusted configuration, never model output."""

import argparse
import json
import os
from contextlib import ExitStack, closing
from dataclasses import asdict

import tiktoken
from neo4j import GraphDatabase

from codeatlas.generation.grounded import ABSTAIN, LangChainChat, grounded
from codeatlas.graph.store import Store
from codeatlas.ingestion.models import Repository

from . import connect
from .adaptive import Adaptive, GraphRetriever, Outcome
from .engines import Dense, Filters, Hybrid, Lexical, scroll
from .optimized import configured, open_store
from .rerank import BGE


def output(result: Outcome, chat: LangChainChat, generate: bool, stream: bool) -> None:
    response = dict(
        plan=asdict(result.plan),
        attempts=result.attempts,
        sufficient=result.sufficient,
        graph_error=result.graph_error,
        rerank_error=result.ranking.fallback,
        evidence=result.evidence.model_dump(),
        scores=[
            {
                **r.model_dump(exclude={"hit": {"document"}}),
                "graph_link": r.hit.document.metadata.get("graph_link"),
            }
            for r in result.ranking.items
        ],
    )
    if not result.sufficient:
        response["answer"] = ABSTAIN
    elif generate or stream:
        claims = grounded(chat, result.plan.question, result.evidence)
        if stream:
            print(json.dumps(response), flush=True)
            for claim in claims:
                print(json.dumps({"answer": claim}), flush=True)
            return
        response["answer"] = "\n".join(claims)
    print(json.dumps(response))


def run(args: argparse.Namespace) -> None:
    if args.collection == "current":
        from codeatlas.sync.index import published
        from codeatlas.sync.jobs import required

        identity = required("ATLAS_SYNC_REPOSITORY")
        with published(required("CODEATLAS_DATABASE_URL"), identity) as (sha, name):
            resolved = argparse.Namespace(**vars(args))
            resolved.collection = name
            search(resolved, identity, sha)
        return
    identity = os.getenv("ATLAS_GRAPH_REPOSITORY", "")
    revision = os.getenv("ATLAS_GRAPH_COMMIT", "")
    search(args, identity, revision)


def search(args: argparse.Namespace, identity: str, revision: str) -> None:
    if not identity or not revision:
        raise ValueError(
            "Set ATLAS_GRAPH_REPOSITORY and ATLAS_GRAPH_COMMIT to the authorized snapshot"
        )
    repo = Repository(identity=identity, commit=revision, branch=None)
    filters = Filters(
        repository=identity, commit=revision, path=args.path, language=args.language
    )
    if (args.classify or args.generate or args.stream) and not os.getenv("LLM_MODEL"):
        raise ValueError(
            "Configure LLM_MODEL for optional classification or generation"
        )
    chat = LangChainChat()
    with ExitStack() as stack:
        db = stack.enter_context(closing(connect()))
        store = open_store(db, configured(), args.collection)
        docs = list(scroll(db, args.collection, filters))
        if not docs:
            raise ValueError("No indexed documents in authorized snapshot and filters")
        graph = None
        password = os.getenv("NEO4J_PASSWORD")
        if password and not args.no_graph:
            driver = stack.enter_context(
                GraphDatabase.driver(
                    os.getenv("NEO4J_URI", "bolt://127.0.0.1:7687"),
                    auth=("neo4j", password),
                    connection_timeout=5,
                    connection_acquisition_timeout=5,
                )
            )
            graph = GraphRetriever(Store(driver, repo), docs, filters, args.depth)
        engine = Adaptive(Hybrid(Dense(store), Lexical(docs)), docs, filters, graph)
        model = (
            BGE(
                os.getenv("ATLAS_RERANK_DEVICE", "auto"),
                int(os.getenv("ATLAS_RERANK_BATCH", "4")),
            )
            if args.rerank
            else None
        )
        outcome = engine.run(
            args.question,
            tiktoken.get_encoding(os.getenv("ATLAS_CONTEXT_ENCODING", "cl100k_base")),
            budget=args.budget,
            k=args.top_k,
            reranker=model,
            classify=chat.classify if args.classify else None,
            retries=args.retries,
            rewrite=args.rewrite,
        )
    output(outcome, chat, args.generate, args.stream)
