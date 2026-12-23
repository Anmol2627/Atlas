# Atlas roadmap

## Phase 12 — v1 release candidate

The public identity is Atlas at Anmol2627/Atlas. The [evaluation plan](EVALUATION.md) covers versioned snapshots, controlled ablations and replayable outputs. The [technical report](REPORT.md) records achieved results and remaining targets. The hosted workflow runs on pushes and pull requests. The maintainer will review CI and open issues before tagging a release.

Open research includes independently reviewed issue localization, multilingual repository-level cases, free-form answer judgments and a larger corpus. Preserve this corpus as a regression suite after viewing results. Select a fresh holdout for future tuning claims. The 30-repository and 500,000-line goals remain scale targets.


## Phase 11 • Production-oriented local deployment

Security regressions, metrics, a separate local stack, connection reuse, scoped cache, CI definition and recovery procedures. The 50-user sustained run measured 11,638 completed requests. The main Python suite measured 82% statement coverage. Large-repository latency, browser coverage, a restore drill and hosted CI verification remain open.

## Phase 10 • Dashboard delivered for local use

Seven connected pages, browser smoke test and an operator launcher are in place. Outstanding work includes testing larger graph layouts, measuring workspace polling cost and testing concurrent clients. No subsequent phase started.

## Phase 9 • Delivered for local integration

REST v1, OpenAPI, eight scoped read tools, stdio, authenticated Streamable HTTP and an SDK example. Follow-up work includes large-repository latency, concurrency and deployment testing. The eight-tool target is met. Service integration tests do not establish the 10,000-request or 50-user targets. DevAgent remains a future consumer.

Phase 8 adds staged repository synchronization, content reuse, Redis/RQ jobs, signed pushes and explicit managed cleanup. Controlled runs reached 1.14–1.48×. The 5× target is open. Profile full-version writes, repeat on larger repositories, validate real Redis and run the Docker deployment before claiming production readiness.

Phase 7 adds routed graph retrieval, optional generation, evidence checks and a development ablation. Still open are unseen repository evaluation, claim-level faithfulness review with a live provider, concurrency and end-to-end latency tests. The final acceptance targets remain open.

Phase 6 adds scoped static graphs and fixture evaluation. Open work includes broader labeled evaluation, authenticated multi-user grants, and a controlled graph-assisted retrieval comparison. Final project targets below remain open.

## Final project acceptance targets

The MCP tool count is verified. The local load and Python coverage targets have scoped measurements in BENCHMARKS.md. Repository-scale quality and latency need a separate final campaign.

| Metric | Target |
|---|---:|
| Repositories indexed | 30+ |
| Lines of code indexed | 500,000+ |
| Verified evaluation queries | 300–500 |
| Baseline Recall@10 | Measure |
| Optimized Recall@10 | ≥90% |
| MRR | ≥0.75 |
| Citation validity | ≥95% |
| Retrieval p95 latency | <500 ms |
| Incremental indexing speedup | ≥5× |
| Context token reduction | 30–40% |
| Load-test requests | ≥10,000 |
| Concurrent simulated users | 50 |
| Test coverage | ≥80% |
| MCP tools implemented | 8 of 8 verified |

Freeze repository SHAs and query labels, keep validation and held-out repositories separate, compare the same queries against the preserved baseline and report hardware, latency boundaries, cache state and failures. Compare incremental and full indexing on identical changes. Measure context against the same generator tokenizer and evidence coverage. Publish raw runs, coverage and callable tool checks before marking any target achieved.

Phase 5 adds optional BGE reranking, overlap removal, AST expansion and bounded evidence. Before wider deployment, repeat on new repositories and languages, measure concurrent service latency and evaluate generated answers. No next phase has started.

Phase 4 implements dense, lexical, symbol and fusion search. Future experiments could measure identifier-heavy queries, persistent postings, new repositories and reranking after approval.

Phase 3 adds a separate controlled chunking and embedding comparison. Future work needs multiple repositories per language, repeated performance trials and evaluation of parent usefulness before broader deployment.

1. Establish a reproducible naive retrieval baseline with Python 3.12, uv, MiniLM, Qdrant, a CLI, optional generation and file relevance metrics.
2. Phase 2 adds Git snapshots, static Tree-sitter extraction and PostgreSQL metadata. Pending approval are recursive and AST parent-child chunking, BGE-M3 and CodeRankEmbed comparisons, BM25, hybrid retrieval, reciprocal rank fusion, cross-encoder reranking and Neo4j.
3. Later work includes query rewriting, decomposition, routing, deduplication, token budgets, grounded citations and Git-diff indexing. Plan FastAPI/Pydantic REST and MCP access, React/TypeScript/Tailwind UI, PostgreSQL, Redis, RQ, GitHub Actions, Prometheus and Grafana.

Keep the Phase 1 fixtures and configuration fixed for comparisons. Add a separate real-world benchmark before drawing general conclusions.
