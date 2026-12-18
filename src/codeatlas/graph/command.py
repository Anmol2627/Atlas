import argparse
import json
import os
import subprocess

from neo4j import GraphDatabase

from codeatlas.ingestion.models import Repository
from codeatlas.ingestion.snapshot import snapshot

from .build import build, scope
from .store import MODES, Store


def options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("operation", choices=["build", "lookup", *MODES])
    parser.add_argument(
        "target", help="source for build, otherwise exact name, file path or UID"
    )
    parser.add_argument("--depth", type=int, default=1)
    parser.add_argument("--limit", type=int, default=25)
    parser.add_argument("--confirmed", action="store_true")


def run(args: argparse.Namespace) -> None:
    repo = Repository(
        identity=os.getenv("ATLAS_GRAPH_REPOSITORY", ""),
        commit=os.getenv("ATLAS_GRAPH_COMMIT", ""),
        branch=None,
    )
    password = os.environ.get("NEO4J_PASSWORD")
    if not password or not repo.identity:
        raise ValueError("Configure NEO4J_PASSWORD and the authorized snapshot")
    with GraphDatabase.driver(
        os.getenv("NEO4J_URI", "bolt://127.0.0.1:7687"),
        auth=("neo4j", password),
        connection_timeout=5,
        connection_acquisition_timeout=5,
    ) as driver:
        store = Store(driver, repo)
        if args.operation == "build":
            try:
                source, entries = snapshot(args.target)
            except subprocess.CalledProcessError as exc:
                raise ValueError(
                    "Cannot read Git snapshot. Check HEAD and repository ownership."
                ) from exc
            if scope(source) != store.key:
                raise PermissionError("snapshot outside grant")
            graph = build(source, entries)
            store.save(graph)
            print(
                json.dumps(
                    dict(
                        scope=store.key,
                        nodes=len(graph.nodes),
                        edges=len(graph.edges),
                        parse_errors=graph.errors,
                    )
                )
            )
        else:
            print(
                json.dumps(
                    store.query(
                        args.operation,
                        args.target,
                        args.depth,
                        args.limit,
                        args.confirmed,
                    )
                )
            )
