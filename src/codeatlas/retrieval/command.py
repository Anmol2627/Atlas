import argparse
import json
import os
import re
import sys

from codeatlas.retrieval import connect

from .engines import Dense, Filters, Hybrid, Lexical, Retriever, scroll
from .rerank import BGE, rank


def present(args: argparse.Namespace, retriever: Retriever, scope: Filters) -> None:
    enabled = args.rerank
    if enabled is None:
        flag = os.getenv("ATLAS_RERANK", "false").lower()
        if flag not in ("true", "false"):
            raise ValueError("ATLAS_RERANK expects true or false")
        enabled = flag == "true"
    model = None
    limit = args.top_k
    if enabled and args.mode != "symbol":
        limit = (
            args.candidates
            if args.candidates is not None
            else int(os.getenv("ATLAS_CANDIDATES", "20"))
        )
        if limit < args.top_k:
            raise ValueError("candidates must be at least top-k")
        model = BGE(
            os.getenv("ATLAS_RERANK_DEVICE", "auto"),
            int(os.getenv("ATLAS_RERANK_BATCH", "4")),
        )
    ranking = rank(args.question, retriever.search(args.question, limit, scope), model)
    if ranking.fallback:
        print(
            f"Reranking failed ({ranking.fallback}), using retrieval order",
            file=sys.stderr,
        )
    selected = ranking.items[: args.top_k]
    bounded = args.context or args.generate
    scores = []
    for i, item in enumerate(selected, 1):
        if not bounded and model is None:
            print(item.hit.model_dump_json(ensure_ascii=True))
            continue
        row = item.hit.model_dump(
            mode="json", exclude={"document"} if bounded else set()
        )
        row.update(
            original_rank=item.original_rank,
            final_rank=i,
            rerank_score=item.rerank_score,
        )
        if bounded:
            scores.append(row)
        else:
            print(json.dumps(row))
    if bounded:
        import tiktoken

        from .context import assemble

        budget = (
            args.budget
            if args.budget is not None
            else int(os.getenv("ATLAS_CONTEXT_BUDGET", "1024"))
        )
        tokenizer = tiktoken.get_encoding(
            os.getenv("ATLAS_CONTEXT_ENCODING", "cl100k_base")
        )
        evidence = assemble([item.hit.document for item in selected], budget, tokenizer)
        output = evidence.model_dump()
        output.update(scores=scores, fallback=ranking.fallback)
        if args.generate and evidence.text:
            from codeatlas.generation import answer

            output["answer"] = answer(args.question, evidence.text)
        print(json.dumps(output))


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
        present(args, retriever, scope)
    finally:
        db.close()
