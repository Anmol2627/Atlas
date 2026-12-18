import argparse
import os
import re

from codeatlas.retrieval import connect

from .engines import Dense, Filters, Hybrid, Lexical, Retriever, scroll


def run_search(args: argparse.Namespace) -> None:
    if not re.fullmatch(
        r"p3_[0-9a-f]{64}_[0-9a-f]{32}|p4_[0-9a-f]{24}_[0-9a-f]{16}", args.collection
    ):
        raise ValueError("Use a collection created by codeatlas build")
    if args.top_k < 1 or not args.question.strip():
        raise ValueError("Expected a nonempty query and positive top-k")
    scope = Filters(
        repository=args.repository,
        commit=args.commit,
        language=args.language,
        path=args.path,
    )
    db = connect()
    try:
        retriever: Retriever
        if args.mode in {"bm25", "symbol"}:
            retriever = Lexical(scroll(db, args.collection, scope), args.mode)
        else:
            from .optimized import configured, open_store

            exact = args.exact or os.getenv("QDRANT_MODE", "local") == "local"
            dense = Dense(open_store(db, configured(), args.collection), exact, args.ef)
            if args.mode == "hybrid":
                bm = Lexical(scroll(db, args.collection, scope))
                retriever = Hybrid(dense, bm, args.dense_k, args.sparse_k, args.rrf_k)
            else:
                retriever = dense
        for hit in retriever.search(args.question, args.top_k, scope):
            print(hit.model_dump_json(ensure_ascii=True))
    finally:
        db.close()
