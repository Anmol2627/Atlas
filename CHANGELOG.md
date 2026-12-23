# Changelog

## Unreleased

- Added a tested CLI walkthrough, benchmark summary and contributor templates for the public repository.

## 1.0.0 release candidate

- Changed the project name, CLI, Python namespace, frontend paths, CI, image and SDK examples to Atlas. See [migration notes](RELEASE_NOTES.md).
- Added eight pinned evaluation repositories, source-derived labels, controlled experiments, paired intervals and reproducible report generation.
- Added the MIT license, contribution and security policies, demo, technical notes and interview exercises. Preserved historical baselines and stored database identities.


## Phase 11

- Added intake limits, secret filtering, shared HTTP quotas, structured diagnostics, request correlation, scoped result caching and connection reuse.
- Added transactional migrations, application and worker instrumentation, separate local production Compose, two Grafana dashboards, CI, runbooks, Locust and security regressions.
- Bumped the ingestion configuration to sync-v3-secret-policy. Existing indexes must be synchronized again to remove newly excluded content. Legacy copies and external backups are not automatically erased.

## Phase 10

- Added a React, TypeScript and Tailwind web dashboard with seven pages, read-only source views and interactive React Flow graphs.
- Extended REST with workspace projections, public GitHub registration, branch and revision selection, five search modes and streamed evidence and claims.
- Added publication and request history, a local operator launcher and a Chrome smoke test against disposable Git data.
- Existing Phase 1 experiments remain unchanged.

## Phase 9

- Added REST v1, health and readiness, repository roles and bounded MCP reads via stdio and Streamable HTTP.
- Added the Python client, disposable integration fixture and configurable RQ queue name.
- Upgraded synchronization artifacts to sync-v2. Run sync once on each existing repository for commit-pinned source context.

## Phase 8

- Added sync, worker, job, delete-index and adaptive current commands with PostgreSQL publication and recoverable version staging.
- Added content-addressed artifacts, Git rename detection, sparse terms, graph relinking and a Redis Compose profile.
- Added signed default-branch push handling, job deduplication and controlled equivalence benchmarks for 1%, 5% and 10% changes.

## Phase 7

- Added the adaptive CLI with scoped graph expansion, optional classification, decomposition, rewriting, reranking and one bounded retry.
- Added claim-level streaming and commit-specific citations validated against exact source fragments.
- Recorded initial and corrected development ablations across five retrieval configurations. Preserved earlier baseline commands.

## Phase 6

- Added optional Neo4j Community, a repository and commit scoped graph CLI, bounded queries and inferred relationships.
- Added static graph fixtures, measured edge accuracy, live integration tests and manual Cypher exercises.
- Recorded final project targets separately from development measurements.

## Phase 5

- Added optional local BGE reranking with configurable batches, original scores, rank traces and fallback. Existing baseline commands remain available.
- Added verbatim evidence with parent expansion, overlap removal, tokenizer budgets and citations to search. Explicit generation uses this evidence.
- Added matched hybrid validation with scoring time, ranking metrics and checks against source snapshots.

## Phase 4 • Unreleased

Added filtered dense, BM25, RRF hybrid and exact symbol searches, contribution traces, Qdrant HNSW benchmarking and binary relevance metrics. Phase 1 search and Phase 3 lookup remain available.

## Phase 3 • Unreleased

Added configurable build and lookup commands, three splitting strategies, three embedding providers, local embedding caching, isolated vector collections, repository-separated declaration retrieval labels and per-query benchmark records.

## Phase 2 • Unreleased

Added ingest, local Git and public GitHub snapshot readers, filtered LangChain documents, typed syntax metadata, PostgreSQL snapshot upserts, progress events, parser fixtures and a throughput benchmark. Phase 1 index and ask remain separate.

## Unreleased

Migrated Phase 1 to LangChain integrations. Existing collection names remain readable. Added repeated-source and legacy retrieval checks.

## 0.1.0 — Phase 1

Added a locked Python environment, bounded local source loading, overlapping token windows, MiniLM encoding, exact Qdrant retrieval with line citations, optional chat generation, CLI, local and Compose configurations, tests and a 22-question evaluation fixture.
