import argparse
from pathlib import Path

from dotenv import load_dotenv


def main() -> None:
    load_dotenv(Path.cwd() / ".env")
    parser = argparse.ArgumentParser(prog="codeatlas")
    commands = parser.add_subparsers(dest="cmd", required=True)
    from codeatlas.graph.command import options

    options(commands.add_parser("graph"))
    sync = commands.add_parser("sync")
    sync.add_argument("source")
    sync.add_argument("--full", action="store_true")
    sync.add_argument("--enqueue", action="store_true")
    job = commands.add_parser("job")
    job.add_argument("job_id")
    job.add_argument("--cancel", action="store_true")
    commands.add_parser("worker")
    delete = commands.add_parser("delete-index")
    delete.add_argument("source")
    delete.add_argument("--confirm-repository", required=True)
    adaptive = commands.add_parser("adaptive")
    adaptive.add_argument("collection")
    adaptive.add_argument("question")
    adaptive.add_argument("--path")
    adaptive.add_argument("--language")
    adaptive.add_argument("--depth", type=int, choices=range(1, 5), default=2)
    adaptive.add_argument("--budget", type=int, default=1024)
    adaptive.add_argument("-k", "--top-k", type=int, default=5)
    adaptive.add_argument("--retries", type=int, choices=(0, 1), default=1)
    for flag in ("no-graph", "rerank", "rewrite", "classify", "generate", "stream"):
        adaptive.add_argument("--" + flag, action="store_true")
    build = commands.add_parser("index")
    build.add_argument("root", type=Path)
    build.add_argument("--size", type=int, default=192)
    build.add_argument("--overlap", type=int, default=32)
    ask = commands.add_parser("ask")
    ask.add_argument("collection")
    ask.add_argument("question")
    ask.add_argument("-k", type=int, default=5)
    ask.add_argument("--generate", action="store_true")
    commands.add_parser("benchmark")
    optimized = commands.add_parser("build")
    optimized.add_argument("source")
    lookup = commands.add_parser("lookup")
    lookup.add_argument("collection")
    lookup.add_argument("question")
    lookup.add_argument("-k", type=int, default=5)
    search_parser = commands.add_parser("search")
    search_parser.add_argument("collection")
    search_parser.add_argument("question")
    search_parser.add_argument(
        "--mode", choices=["dense", "bm25", "hybrid", "symbol"], default="hybrid"
    )
    search_parser.add_argument("-k", "--top-k", type=int, default=5)
    for field in ("repository", "commit", "language", "path"):
        search_parser.add_argument("--" + field)
    search_parser.add_argument("--dense-k", type=int, default=30)
    search_parser.add_argument("--sparse-k", type=int, default=30)
    search_parser.add_argument("--rrf-k", type=int, default=60)
    search_parser.add_argument("--ef", type=int, default=128)
    search_parser.add_argument("--exact", action="store_true")
    search_parser.add_argument("--rerank", action=argparse.BooleanOptionalAction)
    search_parser.add_argument("--candidates", type=int)
    search_parser.add_argument("--context", action="store_true")
    search_parser.add_argument("--budget", type=int)
    search_parser.add_argument(
        "--generate",
        action="store_true",
        help="Send bounded evidence to the configured chat endpoint",
    )
    ingest_parser = commands.add_parser("ingest")
    ingest_parser.add_argument("source")
    ingest_parser.add_argument("--dry-run", action="store_true", help="Skip PostgreSQL")
    args = parser.parse_args()
    if args.cmd in {"sync", "worker", "job", "delete-index"}:
        from codeatlas.sync.command import dispatch

        try:
            dispatch(args)
        except ValueError as exc:
            parser.error(str(exc))
        return
    if args.cmd == "adaptive":
        from codeatlas.retrieval.adaptive_command import run as run_adaptive

        try:
            run_adaptive(args)
        except ValueError as exc:
            parser.error(str(exc))
        return
    if args.cmd == "graph":
        from codeatlas.graph.command import run

        try:
            run(args)
        except (ValueError, PermissionError) as exc:
            parser.error(str(exc))
        return
    if args.cmd == "search":
        from codeatlas.retrieval.command import run_search

        try:
            run_search(args)
        except ValueError as error:
            parser.error(str(error))
        return
    if args.cmd in {"build", "lookup"}:
        from codeatlas.retrieval.optimized import execute

        execute(args)
        return
    if args.cmd == "ingest":
        from codeatlas.ingestion.command import ingest

        raise SystemExit(ingest(args.source, args.dry_run))
    if args.cmd == "benchmark":
        from codeatlas.evaluation import benchmark

        benchmark()
        return
    from codeatlas.embeddings import Encoder
    from codeatlas.generation import answer
    from codeatlas.retrieval import connect, index, search

    encoder = Encoder()
    db = connect()
    try:
        if args.cmd == "index":
            print(index(db, encoder, args.root, args.size, args.overlap))
        else:
            hits = search(db, encoder, args.collection, args.question, args.k)
            evidence = "\n\n".join(
                f"{chunk.path}:{chunk.start}-{chunk.end} ({score:.4f})\n{chunk.text}"
                for chunk, score in hits
            )
            print(evidence.replace("\x1b", "\\x1b"))
            if args.generate:
                print(answer(args.question, evidence).replace("\x1b", "\\x1b"))
    except ValueError as error:
        parser.error(str(error))
    finally:
        db.close()
