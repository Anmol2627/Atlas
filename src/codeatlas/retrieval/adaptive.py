"""Route questions without permitting model-generated queries against the graph."""

import re
from collections import defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from langchain_core.documents import Document
from neo4j.exceptions import DriverError, Neo4jError

from codeatlas.graph.build import digest
from codeatlas.graph.store import Store

from .context import Evidence, Tokenizer, assemble
from .engines import Filters, Lexical, Retriever, SearchResult, fuse, ranked, tokens
from .rerank import Ranking, Reranker, rank

RULES = {
    "callers": r"\b(callers?|calls|invokes|uses|call(?:ed)? by whom)\b",
    "callees": r"\b(callees?|calls to|call|invoke|calls into|called by)\b",
    "dependencies": r"\b(imports?|depends? on|dependencies)\b",
    "impact": r"\b(impact|affected|breaks?|change impact)\b",
    "tests": r"\b(tests?|coverage)\b",
    "bases": r"\b(inherit\w*|extends|base class)\b",
    "references": r"\breferences?\b",
}


@dataclass(frozen=True)
class Plan:
    question: str
    modes: tuple[str, ...]
    queries: tuple[str, ...]


def route(question: str, classify: Callable[[str], str] | None = None) -> Plan:
    if not question.strip() or len(question) > 2048:
        raise ValueError("question must have 1..2048 characters")
    modes = [m for m, pattern in RULES.items() if re.search(pattern, question, re.I)]
    if re.search(
        r"(?i)\b(files|functions|methods|modules|classes)\s+(?:call|invoke)\b", question
    ):
        modes = ["callers", *(m for m in modes if m not in ("callers", "callees"))]
    if re.fullmatch(r"[\w$.]+", question.strip()):
        modes = ["symbol"]
    elif (
        not modes
        and classify
        and not re.match(r"(?i)^(how|explain|where|describe)\b", question)
    ):
        try:
            choice = classify(question).strip().lower()
            if choice in RULES:
                modes = [choice]
        except Exception:
            pass
    parts = re.split(r"(?i)\s+(?:and then|and|then)\s+|[;?]\s*", question)
    queries = [question]
    if len([p for p in parts if p.strip()]) > 1:
        queries.extend(p.strip() for p in parts if p.strip())
    rewrite = re.sub(r"(?i)\b(?:who calls|invokes)\b", "callers", question)
    rewrite = re.sub(r"(?i)\bdepends on\b", "imports", rewrite)
    queries.append(rewrite)
    return Plan(
        question, tuple(modes[:2]) or ("hybrid",), tuple(dict.fromkeys(queries))[:4]
    )


class GraphRetriever:
    """Join scoped graph nodes to exact indexed source spans."""

    def __init__(
        self,
        store: Store,
        documents: Sequence[Document],
        filters: Filters,
        depth: int = 2,
    ):
        if (
            not filters.repository
            or not filters.commit
            or store.key != digest(filters.repository, filters.commit)
        ):
            raise PermissionError("graph and retrieval scopes differ")
        if not 1 <= depth <= 4:
            raise ValueError("depth must be 1..4")
        self.store, self.filters, self.depth = store, filters, depth
        self.paths: dict[str, list[Document]] = defaultdict(list)
        self.names: set[str] = set()
        for d in documents:
            if filters.allows(d):
                self.paths[d.metadata["path"]].append(d)
                self.names.update(d.metadata.get("definitions", []))
        for group in self.paths.values():
            group.sort(key=lambda d: d.metadata["start_byte"])

    def expand(
        self, plan: Plan, seeds: Sequence[SearchResult], k: int
    ) -> list[SearchResult]:
        if k < 1:
            return []
        terms = re.findall(r"[\w$/.-]+", plan.question)
        explicit = re.findall(r"\x60([^\x60]+)\x60", plan.question)
        candidates = [
            t.rstrip(".")
            for t in terms
            if t.rstrip(".") in self.names or t.rstrip(".") in self.paths
        ]
        # Do not guess another root for an explicitly named, missing symbol.
        requested = re.search(
            r"(?i)\b(?:who calls|callers of|callees of|files invoke|functions call)\s+([\w$./-]+)",
            plan.question,
        )
        if requested and not explicit:
            candidates = [requested[1].rstrip(".")]
        scores: list[tuple[Document, float]] = []
        for mode in plan.modes:
            if mode not in RULES:
                continue
            targets = explicit or candidates
            if not targets:
                targets = [
                    h.document.metadata["path"]
                    if mode == "dependencies"
                    else (h.document.metadata.get("symbol") or "").split(".")[-1]
                    for h in seeds[:2]
                    if self.filters.allows(h.document)
                ]
            for target in list(dict.fromkeys(t for t in targets if t))[:2]:
                for edge in self.store.query(mode, target, depth=self.depth, limit=20):
                    node = edge["node"]
                    if node["scope"] != self.store.key or node["kind"] == "Repository":
                        continue
                    group = self.paths.get(node["path"], [])
                    if node["kind"] != "File":
                        group = [
                            d
                            for d in group
                            if d.metadata["start_byte"]
                            <= node["offset"]
                            < d.metadata["end_byte"]
                        ]
                    for i, doc in enumerate(group[:2]):
                        score = (0.75 if edge["inferred"] else 1.0) / (
                            edge["depth"] * (i + 1)
                        )
                        info = dict(
                            mode=mode,
                            root=target,
                            depth=edge["depth"],
                            inferred=edge["inferred"],
                        )
                        scores.append(
                            (
                                doc.model_copy(
                                    update={
                                        "metadata": {**doc.metadata, "graph_link": info}
                                    }
                                ),
                                score,
                            )
                        )
        return ranked(sorted(scores, key=lambda x: -x[1]), "graph", k, self.filters)

    def search(self, query: str, k: int, filters: Filters) -> list[SearchResult]:
        if filters != self.filters:
            raise PermissionError("scope changed")
        return self.expand(route(query), [], k)


@dataclass
class Outcome:
    plan: Plan
    ranking: Ranking
    evidence: Evidence
    attempts: int
    sufficient: bool
    graph_error: str | None


class Adaptive:
    def __init__(
        self,
        hybrid: Retriever,
        docs: Sequence[Document],
        filters: Filters,
        graph: GraphRetriever | None = None,
    ):
        if (
            not filters.repository
            or not filters.commit
            or (graph and graph.filters != filters)
        ):
            raise PermissionError("expected one authorized snapshot")
        self.hybrid, self.filters, self.graph = hybrid, filters, graph
        self.symbols = Lexical(docs, "symbol")

    def retrieve(
        self, plan: Plan, k: int, attempt: int = 0
    ) -> tuple[list[SearchResult], str | None]:
        lists: dict[str, Sequence[SearchResult]] = {}
        for i, q in enumerate(plan.queries):
            lists[f"query{i}"] = [
                h
                for h in self.hybrid.search(q, k, self.filters)
                if self.filters.allows(h.document)
            ]
        if plan.modes == ("symbol",):
            lists["symbol"] = self.symbols.search(plan.question, k, self.filters)
        seeds = lists["query0"]
        error = None
        if plan.modes[0] in RULES:
            if self.graph:
                try:
                    lists["graph"] = self.graph.expand(plan, seeds, k)
                except (DriverError, Neo4jError, TimeoutError, OSError) as exc:
                    error = type(exc).__name__
            else:
                error = "graph unavailable"
        if attempt:
            for i, name in enumerate(
                re.findall(r"\x60([^\x60]+)\x60", plan.question)[:2]
            ):
                lists[f"retry{i}"] = self.symbols.search(name, k, self.filters)
        combined = (
            fuse(lists, k, filters=self.filters) if len(lists) > 1 else list(seeds)
        )
        graph_docs = {h.key: h.document for h in lists.get("graph", ())}
        for hit in combined:
            if hit.key in graph_docs:
                hit.document = graph_docs[hit.key]
        return combined, error

    def run(
        self,
        question: str,
        encoding: Tokenizer,
        budget: int = 1024,
        k: int = 5,
        reranker: Reranker | None = None,
        classify: Callable[[str], str] | None = None,
        retries: int = 1,
        rewrite: bool = False,
    ) -> Outcome:
        if retries not in (0, 1) or not 1 <= k <= 20:
            raise ValueError("expected 0..1 retries and 1..20 results")
        full = route(question, classify)
        for attempt in range(retries + 1):
            plan = (
                full if rewrite or attempt else Plan(question, full.modes, (question,))
            )
            hits, error = self.retrieve(plan, 20 * (attempt + 1), attempt)
            ranking = rank(question, hits, reranker)
            ranking.items = ranking.items[:k]
            evidence = assemble(
                [x.hit.document for x in ranking.items], budget, encoding
            )
            enough = supported(plan, ranking, evidence)
            if enough or not budget:
                break
        return Outcome(plan, ranking, evidence, attempt + 1, enough, error)


def supported(plan: Plan, ranking: Ranking, evidence: Evidence) -> bool:
    if not evidence.citations:
        return False
    if plan.modes[0] in RULES:
        return any(
            "graph" in ranking.items[c.rank - 1].hit.trace for c in evidence.citations
        )
    if plan.modes == ("symbol",):
        return any(
            "symbol" in ranking.items[c.rank - 1].hit.trace for c in evidence.citations
        )
    markers = re.findall(r"\x60([^\x60]+)\x60", plan.question)
    code = evidence.text
    for citation in evidence.citations:
        code = code.replace(citation.label, "")
    if markers:
        return all(t in code for t in markers)
    words = {
        w
        for w in tokens(plan.question)
        if len(w) > 3
        and w
        not in {
            "what",
            "which",
            "does",
            "where",
            "this",
            "that",
            "explain",
            "code",
            "function",
            "repository",
            "from",
            "with",
            "about",
            "implemented",
        }
    }
    return bool(words.intersection(tokens(code)))
