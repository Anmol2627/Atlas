# Atlas v1 technical report

**Research question.** When a developer has only a question and a pinned Git revision, which retrieval method helps them open the right file, at what cost, and how often can an answer be grounded in that file?

[Run the experiments](EVALUATION.md) · [Inspect raw results](../benchmarks/results/v1) · [Read the generated tables](../benchmarks/results/v1/tables.md)

![File Recall at 10](../benchmarks/results/v1/recall.svg)

## Findings

Adaptive retrieval located 90.17% of expected files in the top ten, compared with 70.25% for fixed-size dense search. That is **19.93 percentage points**, or **28.36% relative improvement** using unrounded means. The paired repository bootstrap interval for this change was +15.76 to +24.43 points. Adaptive MRR@10 was 0.788, but the first cited file was correct for only 268 of 395 questions. Finding a relevant file somewhere in the list leaves work for the answer stage.

**Recommendation.** Keep MiniLM with AST and hybrid retrieval as the interactive default where the 500 ms p95 goal matters. Offer adaptive retrieval for dependency questions and explicit identifiers where extra time is acceptable. This is a recommendation for future validation. We did not test a new policy that switches between these rows. On this workload hybrid p95 was 386.9 ms, adaptive p95 was 613.2 ms and cross-encoder reranking reached 944.9 ms. No single arm reached both 90% file Recall@10 and sub-500 ms p95.

| Matched comparison | Observed effect | Interpretation |
|---|---|---|
| AST vs fixed | MRR@10 rose from 0.527 to 0.603. Recall@10 slipped from 70.25% to 69.39%. | Some relevant files moved up while others disappeared from the top ten. More symbol-sized chunks compete for the same 20 slots. The experiment does not isolate this mechanism. |
| Hybrid vs AST | Recall@10 reached 74.98%. Cross-file recall rose from 73.10% to 91.86%. | Explicit identifiers suit lexical matching. Dependency recall still fell from 25.71% to 24.32%. |
| Rerank vs hybrid | 23 queries improved, 362 tied and 10 regressed in Recall@10. The paired change interval spans −0.13 to +3.32 points. | Reranking improves first-result accuracy on this set, but cannot retrieve missing candidates. Its recall advantage is uncertain. |
| Adaptive vs hybrid | 89 improved, 288 tied and 18 regressed. Dependency recall rose from 24.32% to 87.07%. Cross-file recall fell from 91.86% to 89.24%. | Explicit file paths are useful graph seeds. The adaptive system also changes routing and query fusion, so the total gain cannot be attributed solely to traversal. |

The 23 semantic cases scored 21/23 for fixed, hybrid and adaptive, and 22/23 for AST and reranking. A single case moves this score by 4.35 points. The headline improvement is driven by structural tasks in a template-heavy dataset. It is weak evidence about conversational questions.

### Failure analysis

For [Requests](../benchmarks/results/v1/psf-requests.json), question 13 asks for imports of `src/requests/packages.py`. AST dense placed `compat.py` ninth. Fusion moved it outside the top ten. The adaptive trace had two graph contributions and put it first. A matching filename alone often returns the importing file.

Question 3 asks where `patch` is defined and which files import it. Hybrid retrieved both labeled files. Adaptive retained `api.py` but lost `__init__.py` from the first ten. There were zero graph contributions on this query, as on 15 of the 18 adaptive regressions. The route decomposes the question and fuses more searches. Inspect decomposition and file diversity before blaming graph edges.

For [HTTPX](../benchmarks/results/v1/encode-httpx.json), question 64 asks what `httpx/_config.py` imports. Hybrid had `_types.py` at rank ten. Reranking promoted test files and neither expected module remained in the first ten. Evaluate an import-specific router on new validation projects before changing production behavior.

The adaptive evidence averaged 1,253.4 tokens versus 1,823.1 for fixed, a 31.25% reduction at the same budget. Chunk boundaries and candidate order both changed. This comparison cannot isolate the effect of deduplication. Adaptive source-span checks passed for all 3,950 emitted context spans. Address validity alone cannot establish factual accuracy.

## System and experimental units

Atlas reads Git objects or bounded GitHub snapshots as untrusted data. A LangChain document loader emits filtered source with path and content metadata. Tree-sitter supplies syntax ranges and the graph builder adds statically resolvable edges. PostgreSQL records the published snapshot in serving mode. The controlled search experiment instead builds a separate in-memory Qdrant collection for each repository and chunker and a dedicated Neo4j scope per commit. This avoids mixing versions and isolates exact ranking from approximate search and API caching.

Each experimental unit is a query in one repository. Every arm receives the same query and scope. The primary outcome is macro-averaged file Recall@10. Secondary outcomes include Recall@5, MRR@10, nDCG@10, file hit at rank one, retrieval latency, evidence tokens and process memory. File-level scoring intentionally gives one slot to the first occurrence of a path. An irrelevant region in an otherwise relevant file can still get credit. A declaration-level metric is stricter.

## Data and contamination controls

- Selection used 60 questions about declarations in one pinned more-itertools file. Recursive and fixed chunking were compared with AST using MiniLM. All three encoders were then compared using AST. No exhaustive Cartesian search was performed.
- The prior ts-extras set and early self-repository experiments were already inspected. Their results remain [historical](BENCHMARKS.md). The tiny CLI fixture is a smoke test. None are pooled with the release holdout.
- The [frozen split](../benchmarks/configs/release.toml) covers Requests, HTTPX, Packaging, Flask, Click, attrs, h11 and tqdm. The [manifest](../benchmarks/datasets/repos.json) records each Git SHA, filtered snapshot digest, file count and physical line count. The corpus includes only accepted Python files, including tests. Skipped files are outside the relevance universe.
- All 395 questions were committed before scoring. The 23 semantic prompts were written against inspected declarations and checked for a literal anchor. The other 372 have programmatically generated labels. The independent Python AST oracle sampled at most 12 cases per repository per category using seed 42. It yielded 96 symbol queries, 96 cross-file queries, 96 dependency queries and 84 test-discovery queries. No human panel adjudicated these labels.
- Symbol prompts name a unique public top-level declaration. Cross-file gold includes its declaration and explicit importers from its defining module. Dependency prompts name the source file and score local from-import destinations. Test prompts match syntactic names and attributes in test files. This misses aliases, dynamic imports and unrecognized test layouts. Shared names can give false positives. Multiple paths can legitimately answer a semantic prompt despite a single known label.
- [CodeSearchNet](https://github.com/github/CodeSearchNet) provides a useful function-search benchmark. The primary outcome here requires commit-scoped sets of files with import and test relations, so its function-level judgments were not mixed in. These tasks approximate file localization. They do not establish issue-resolution accuracy or performance on natural issue reports. Model pretraining overlap with public code is unknown. Reusing these answers for tuning requires a new independent test.

## Controlled interventions

| Arm | Intervention | Comparison |
|---|---|---|
| fixed | MiniLM, 192-token windows with 32 overlap, exact cosine | Matched naive reference on the new corpus |
| ast | Same encoder and size, Tree-sitter split points and parent metadata | Chunk boundaries against fixed |
| hybrid | AST with BM25 and dense retrieval fused by reciprocal rank | Lexical contribution against AST |
| rerank | Rescore hybrid’s 20 chunks using BAAI/bge-reranker-v2-m3 | Reordering cost and quality against hybrid |
| adaptive | Hybrid with rules, decomposition, symbol lookup and bounded Neo4j expansion when routed | Combined routing effect against hybrid |

The selected model was already MiniLM, so the AST dense row also represents the selected encoder. Reranking and adaptive retrieval are sibling experiments. Comparing them cannot isolate the graph alone. For a graph-only comparison see the separate development ablation.

Normalized MiniLM vectors have 384 dimensions. Their dot product is cosine similarity. LangChain’s HuggingFaceEmbeddings supplies normalized vectors to QdrantVectorStore. The hybrid retriever takes up to 30 candidates per channel. Atlas sums 1/(60 + rank) over the channels that returned each unique chunk. A first-place dense hit that ranks third lexically gets 1/61 + 1/63, approximately 0.03227. An isolated lexical winner gets 1/61, approximately 0.01639. This avoids combining incompatible raw score scales.

The cross-encoder sees both query and chunk, in batches of four truncated at 512 tokens. Graph search follows supported edges to depth two and limits each traversal to 20 results. Inferred links carry a lower weight. Context assembly processes the first ten chunks, expands parents where possible, subtracts overlapping byte ranges and counts the entire rendered evidence with cl100k_base up to 2,048 tokens. Retrieval timing excludes context assembly. Rerank time includes the measured hybrid stage plus the new ordering stage.

## Scoring and uncertainty

For a gold set G and unique top-k paths P, recall is |G ∩ P| / |G|. MRR averages 1/rank for the first relevant result, with zero for a miss. Binary nDCG divides discounted relevant hits by an ideal ranked list. Top-one localization measures whether the first returned file belongs to G. No missed case is removed. Retrieval latency is wall-clock milliseconds after warmup. p95 uses the nearest rank. Entries are timed in a fixed order, so thermal state, caches and scheduling can bias latency.

The paired percentile interval resamples eight whole repositories with replacement 2,000 times. Each draw keeps all queries for a sampled project and calculates the query-weighted mean difference. Pairing holds the query constant. Clustering avoids treating highly similar templates within a repository as independent draws. With only eight projects, the intervals are descriptive. They cannot repair unrepresentative sampling.

## Answer protocol

The extractive response is the first cited file. Correctness requires membership in the expected set. Support requires the returned file to appear in the retrieved list with a verified first citation. Span validity checks commit, repository, byte bounds, one-based line numbers and verbatim evidence. Support is largely guaranteed by construction and can coexist with an incorrect file.

A second pilot asks for a single Python identifier on all 23 semantic questions. The fixed prompt and [runner](../benchmarks/runners/answers.py) use adaptive context, a LangChain prompt template, a local Ollama transport and the normal grounding gate. The first accepted claim is scored by exact name. An answer is supported if its cited block contains a declaration matching that name. The citation gate checks source number and a verbatim quote, which is a weaker test than support. Abstentions and rejected output count as incorrect on these answerable questions. This does not judge general explanatory prose.

### Local generation failed its output contract

The [bounded pilot](../benchmarks/results/v1/answers.json) used the cached Llama 3.2 1B model via Ollama 0.34.0. The adaptive context contained the expected declaration in **16 of 23** cases. **Zero of 23** responses yielded an accepted answer. End-to-end exact accuracy was zero. Faithfulness and citation validity conditional on emitting an answer are **undefined** because no claims passed the gate. The system withheld every answer even though the model did not explicitly return ABSTAIN.

An initial server discovery timeout and cold inference failures produced no complete measurements. An unbounded client also generated over 2,000 tokens on a request intended to return one identifier. We changed the pilot transport to native Ollama with one warmup request, temperature zero, seed 42 and a limit of 128 new tokens for all questions. This is a revised diagnostic protocol. It cannot establish the behavior of every provider or the production OpenAI-compatible client.

A [second run](../benchmarks/results/v1/answers-diagnostic.json) reproduced all 23 SHA-256 response digests. The first nonblank line failed JSON decoding in every case. Six responses reached the token limit. That accounts for only a subset of the failures. The retained artifacts include per-question decisions, hashes and token counts. They omit raw model text to avoid republishing source excerpts. One cannot independently reparse the original prose from a hash alone. To investigate, run the same prompt on a fresh validation set with constrained JSON output and compare schema acceptance, quote containment, abstentions and semantic accuracy separately. Keep retrieval-only mode enabled by default.

## Index publication

At 1%, 5% and 10% changed files, the staged index matched a same-commit rebuild for point payloads, graph data and vectors within the configured tolerance. Peak absolute vector error was below 0.000000083. The respective full/incremental time ratios were 0.994×, 1.162× and 1.042×. None met 5×. The first case reused 299 of 300 embeddings, yet took 6.35 seconds against 6.31 seconds for a full rebuild. That difference is too small for a confident slowdown claim from one trial.

The [publisher](../atlas/sync/index.py) still creates a new vector collection, uploads the version's points and saves the graph before changing the active pointer. That keeps partially written versions away from readers. Embedding reuse eliminates only one part of the work. Instrument snapshot reading, embedding, upload, graph save and publication separately, repeat in alternating order and inspect median differences before redesigning storage.

## Load and resource use

The [release load run](../benchmarks/results/v1/load-v1.json) completed 4,096 measured requests across four stages with zero observed errors. At ten users, p95 dropped from 170.32 ms without caching to 45.79 ms with caching. The warm 25-user stage recorded 50.91 requests/s at 59.94 ms p95. With 50 users, the warm stage recorded 2,041 requests at 102.45 requests/s, p50 24.47 ms, p95 53.49 ms and p99 79.66 ms. Peak sampled server memory at 50 users was 505.1 MiB. The small difference in tail latency between the two warm stages is not a scaling law. Compare the [earlier sustained 50-user study](../benchmarks/results/load-sustained.json) separately. The release stages alone fall short of 10,000 requests.

The retrieval process peaked at 2,548 MiB, with 1,284 MiB of peak Torch device allocations. The largest AST corpus, Packaging with 5,055 chunks, measured 1,345.3 ms adaptive p95 versus 150.0 ms for h11 with 618 chunks. The extra dense searches from decomposition, exact scanning, filters and traversal are candidates for profiling. These different projects also have different query mixes. The measurements do not identify a single latency bottleneck.

## Conditions and limitations

The release host ran Windows 11 build 26300, Python 3.12.10, Intel family 6 model 186, 12 logical CPUs and 16,802,910,208 bytes of RAM. Validation used CPU inference with batch four. The repository run used an NVIDIA GeForce RTX 2050, Torch 2.8.0+cu126, MiniLM batch 32, half-precision reranking and two Torch CPU threads. Each raw run records model revisions. See [model records](BENCHMARKS.md) and [the lockfile](../uv.lock). Process working-set peaks on Windows include libraries and allocations retained from earlier repositories. Torch device peaks omit non-Torch allocations and the database processes.

An initial attempt exhausted virtual memory loading the reranker during CPU validation. No held-out scores came from it. The incomplete CodeRankEmbed validation was rerun after restarting. Some CPU trials overlapped setup work. Held-out scoring ran separately from the model sweep and service tests, with ordinary background activity. The timings are measurements on this host, without repeated-run precision guarantees.

The synchronization comparison changes 1, 5 or 10 files in a 100-file synthetic Git project. It compares a staged update to a full rebuild of the same SHA, checking chunk metadata, graph and numerical vector agreement within tolerance. The workload uses local Qdrant, temporary PostgreSQL and local Neo4j. The loopback Locust workload uses a separate 30-file repository, 60 chunks, five repeated searches and a single API process. Each stage lasts 25 seconds including ramp-up, with a 250–650 ms user wait. Reported latency includes only successful requests after ramp-up. This cannot predict throughput on unique queries or a shared internet service.

## Release checks and acceptance

| Criterion | Status | Evidence or limitation |
|---|---|---|
| Reproducible experiments | Local pass | Offline report replay, fixed seeds and snapshot digests. An independent machine has not repeated inference. |
| Traceable measurements | Pass for this protocol | [Inputs](../benchmarks/datasets), [raw outcomes](../benchmarks/results/v1), [tables](../benchmarks/results/v1/tables.md) and diagnostic failures are retained. |
| Installation and demo | Local pass | Locked install, CLI, Docker image smoke, live REST and MCP tests, Edge desktop and mobile-width workflows. |
| Documentation | Prepared | [Main guide](../README.md), [demo](DEMO.md), [security](../SECURITY.md), [release notes](../RELEASE_NOTES.md) and [résumé evidence](INTERVIEW.md). |
| Stable v1 release | Pending | Generation pilot failed. Review hosted CI and resolve release blockers before tagging. |
| Independent explanation | Pending student attempt | Complete the exercise and respond to the interview questions in [practice](INTERVIEW.md). |

The full Python suite passed 81 tests with one Starlette/AnyIO deprecation warning. [Coverage](../benchmarks/results/v1/coverage.json) was 2,623 of 3,199 Python statements (81.99%) in the main process. After the final diagnostics and answer data were added, the five release tests passed separately, including offline regeneration of the chart and tables. A shared Windows pytest temporary directory caused a permission error during one rerun. A fresh local base directory and disabled cache provider resolved it. The test suite does not measure browser code coverage.

A locked offline sync worked after an earlier Windows lock on the retired launcher cleared. The local CLI returned celsius.py lines 1–2 first and reproduced the historical 22-question fixture scores. The built atlas:1.0.0 image served the UI, OpenAPI docs and health endpoint and denied an unauthenticated workspace request with HTTP 401. The first Chrome launch exited before testing. Edge passed all seven pages including the temporary repository lifecycle and mobile-width checks. The complete production Compose stack was not redeployed for v1. These checks preceded the first public source push.

## Targets still open

Eight Python repositories and 148,688 physical lines are below the 30-repository and 500,000-line goals. The 395 cases meet the numerical range but do not provide 300 independent human judgments. File Recall@10, MRR@10 and mean token reduction reached their targets on this split. Evidence-span validity passed the numerical threshold, while generated-answer citation quality is unmeasured. Adaptive p95 missed 500 ms. Incremental speedup missed 5×. The v1 test exercised 50 users but stayed below 10,000 requests. Earlier sustained measurements remain separate. All eight MCP tools were exercised by the live integration test.
