import argparse
from pathlib import Path

from dotenv import load_dotenv


def main() -> None:
    load_dotenv(Path.cwd() / ".env")
    parser = argparse.ArgumentParser(prog="codeatlas")
    commands = parser.add_subparsers(dest="cmd", required=True)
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
    ingest_parser = commands.add_parser("ingest")
    ingest_parser.add_argument("source")
    ingest_parser.add_argument("--dry-run", action="store_true", help="Skip PostgreSQL")
    args = parser.parse_args()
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
