# Atlas benchmarks

Historical experiment records identify snapshot `c76ad293a7f19933e49d21697549e15160acc1b9`. Its [public commit](https://github.com/Anmol2627/Atlas/commit/4cbb414dc9fbdfdce37d099b89be05b72db4cdbc) has the same Git tree. Commit IDs changed when the author email was made private before publication. The original raw measurements are preserved.

## Phase 12 — frozen release evaluation

Start with the [technical report](REPORT.md), [generated tables](../benchmarks/results/v1/tables.md), [raw outputs](../benchmarks/results/v1) and [reproduction guide](EVALUATION.md). The new results count distinct files from the first 20 chunks. Earlier phases report different corpora, cutoffs, retrieval units and deployment conditions. Read each in its own scope. The original 22-question synthetic fixture remains accessible with `uv run atlas benchmark`.


## Phase 11 • Windows reliability experiment

### Deployment checks

The staged Docker build used 913,405 bytes of selected files after Windows denied direct access to a pytest cache. The isolated local Compose project ran both schema migrations, served the React dashboard and passed readiness. API and worker became healthy. Prometheus reported both targets up, a real HTTP 401 sample and nonnegative queue depth. Grafana returned four service and six pipeline panels. Runtime UID was 10001. No .env files or frontend node_modules were present in /app. Neo4j initially exited 137 on shutdown without an OOM event. A 90-second grace period yielded exit 0 on retry. API and Qdrant reported 143 on SIGTERM. Normal shutdown of in-flight jobs and disaster recovery have not been demonstrated under failure load.

The expanded Chrome test against the host API and real development stores passed all seven pages. It verified a cache hit, different correlation IDs, a 403 for an unauthorized repository and a 404 for a deleted snapshot. The first hybrid search in this separate browser run took **17,016 ms** in the API log. The warm fixture percentiles below do not describe cold model startup.

### Scope

The Python coverage run exercised Docker-backed API and MCP integration plus Neo4j using local test scopes. Pytest passed 76 tests in 112.19 seconds with one Starlette TestClient deprecation warning. Coverage.py 7.13.1 measured 2,623 of 3,199 Python statements in atlas, or 82.0%. This is process-local statement coverage. It excludes the frontend, branch coverage and separately launched interpreters.

The host ran Windows 11 build 26300, Intel Family 6 Model 186, 12 logical CPUs and 16,802,910,208 bytes of RAM. Docker Desktop reported 8,141,942,784 bytes and 12 CPUs. API and Locust ran on the host. PostgreSQL, Redis, Qdrant and Neo4j ran in Docker. No GPU generation, remote LLM, frontend or WAN requests were part of the measurement.

The generator commits 30 synthetic Python modules with 60 chunks using MiniLM and AST indexing. The server permits only the test alias to a disposable read key and listens on a random loopback port. Each user cycles a hybrid natural-language query, sparse identifier, exact declaration, dense natural-language query and graph caller query with a random 250–650 ms think time. Each asks for three results pinned to the fixture SHA. Non-200 responses, empty results or mismatched scope count as failures. The quota is raised to 60,000 per minute in the harness alone. Logging is suppressed. Five warmup requests precede each stage. Redis is disabled for the first stage. Model and query embedding caches can still be warm.

Locust 2.43.3 spawns ten users per second for a 25-second run per stage. Count only requests begun after all users spawned and completed by stop. Throughput includes failed requests. The nearest-rank percentiles use successful end-to-end responses including JSON validation. Memory is peak sampled host API process RSS every 250 ms, including the fixture builder. It excludes Locust and Docker. Windows can page memory out. These short repeated-query samples measure a favorable cache workload. No inference about large repositories or independent production traffic is warranted.

### Measured before and after

The first version used a new PostgreSQL connection, Neo4j driver and Qdrant client on each missed read with eight outstanding slots. The optimized version reuses per-thread SQL connections with independent transactions, reuses driver pools, avoids scrolling all vectors in dense mode and allows 64 outstanding reads behind the same four threads. Changes were evaluated together. Host load, ramp duration and random think times varied. This comparison cannot attribute the difference to one change alone.

| Users | Result cache | Requests | Responses/s | p50 ms | p95 ms | p99 ms | Errors | Peak MiB |
|---:|---|---:|---:|---:|---:|---:|---:|---:|
| 10 | Off, initial | 106 | 5.81 | 2530.41 | 5024.80 | 5127.21 | 62 | 592.1 |
| 10 | Warm, initial | 483 | 19.90 | 45.82 | 92.38 | 121.09 | 2 | 546.7 |
| 25 | Warm, initial | 952 | 44.07 | 58.24 | 315.66 | 876.81 | 92 | 546.6 |
| 50 | Warm, initial | 1955 | 97.49 | 63.04 | 103.76 | 122.15 | 217 | 550.9 |
| 10 | Off, optimized | 447 | 18.75 | 61.69 | 177.08 | 324.54 | 0 | 542.0 |
| 10 | Warm, optimized | 510 | 21.02 | 22.20 | 40.75 | 63.71 | 0 | 498.6 |
| 25 | Warm, optimized | 1140 | 51.67 | 26.60 | 55.80 | 77.02 | 0 | 500.3 |
| 50 | Warm, optimized | 1996 | 99.14 | 35.81 | 101.17 | 421.08 | 0 | 504.7 |

All initial errors were HTTP 503. The initial 50-user p95 excludes 217 failed responses. Inspect [initial](../benchmarks/results/load-initial.json) and [optimized](../benchmarks/results/load.json) stage records. For the initial implementation use the original recorded results. Current code reruns the optimized workload. Memory checks stopped two attempts before traffic and both were retried serially.

### Sustained optimized run

[Measured 50-user run](../benchmarks/results/load-sustained.json) with a 120-second Locust duration, including ramp, covered more than one 60-second TTL window. It recorded 11,638 completed requests in 115.017 measured seconds, 101.18 requests/s, zero recorded failures and 543.2 MiB peak API RSS. p50 was 33.31 ms, p95 was 83.90 ms and p99 was 123.61 ms. This workload meets the request count and simulated user targets. The repeating query set is intentionally cache-friendly. [Python coverage summary](../benchmarks/results/coverage.json) records the exact denominator.

### Reproduction

Use the Phase 8 local .env and four Docker services, Python 3.12 and cached MiniLM weights. Run from the project root. Locust stays in its own environment so its concurrency dependencies cannot alter the API interpreter.

```powershell
uv sync --locked
uv venv data/load-venv --python 3.12
uv pip install --python data/load-venv/Scripts/python.exe locust==2.43.3
uv run python benchmarks/run_load.py
$env:ATLAS_SUSTAINED='1'
$env:ATLAS_LOAD_REPORT='load-repeat-long.json'
uv run python benchmarks/run_load.py
Remove-Item Env:ATLAS_SUSTAINED, Env:ATLAS_LOAD_REPORT
```

The ordinary run writes load-repeat.json. The optional long run uses 50 users for 120 seconds. The script removes only the new index and keeps the disposable Git source and diagnostics in ignored data/. Use the Phase 9 integration environment below with coverage run --source=atlas -m pytest followed by coverage report. The security tests cover denied reads, size limits, rate limits, link checks and cache entry integrity.

## Phase 10 • Dashboard verification

The full Python run using the Phase 9 command below passed 63 tests in 113.66 seconds, with one Starlette TestClient deprecation warning. TypeScript and Vite production build passed. The initial JavaScript bundle measured 264.77 kB (83.47 kB gzip) in the final build. Graph and code are separate lazy chunks. Vite reported ignored dependency use-client directives.

From frontend, npm run verify used installed Chrome, Uvicorn on an ephemeral port, local Docker services, an isolated RQ queue and a generated two-file Git commit. The passing run exercised all seven pages including indexing, hybrid search, retrieval-only assistant streaming, opening a citation, traversing an inferred caller, previewing code and deleting the fixture index. Captures covered a 1440-pixel desktop and a 390-pixel Overview without horizontal overflow. No live model generation, multi-user load test or frontend latency distribution was measured.

A separate read-only check of pallets/itsdangerous found two listed branches. Main resolved to 672971d66a2ef9f85151e53283113f33d642dabd. Reloading that SHA produced the same 50 archive entries. The first sample URL for sindresorhus/is-positive returned HTTP 404. Registry validation tests use isolated GitHub response data. The Chrome run used a local fixture.

The UI reads summaries from benchmarks/results at build time. Existing adaptive.json development results include naive Recall@5 of 59.17% and graph Recall@5 of 80.83%. The separate retrieval-test-hnsw.json test has dense Recall@10 of 62.5% and hybrid Recall@10 of 50%. incremental.json reports 1.14–1.48×. These are prior experiments. The browser reports round-trip time per search, which includes network and server overhead.

## Phase 9 • Service verification on Windows

Combined Pytest run with live API and Neo4j integration enabled on 2026-12-19 passed 62 tests in 88.17 seconds with one Starlette TestClient warning about the deprecated AnyIO BlockingPortal alias. Ruff lint and formatting passed for the checked code. Mypy passed on 54 files. The elapsed time measures the complete test suite. No throughput, network p95 or load-test result was collected.

The live fixture created a three-file Git commit, used a disposable Redis queue with RQ SimpleWorker, published and reindexed via REST, checked status, pagination, graph, adaptive citations, SHA conflicts and deletion. Storage was PostgreSQL, Redis, Qdrant and Neo4j. The official MCP client discovered eight tools on both transports and invoked all eight using authenticated in-process ASGI Streamable HTTP. A subprocess stdio client invoked find_symbol. Both tested denied access and invalid depth. The fixture verified cost at line 2, exact source after an uncommitted edit, and positive search credit. These checks cover a small fixture without public network deployment or live LLM generation.

Reproduce from the project root with the Phase 8 Docker stack, matching .env and cached models. Use a fresh temporary directory for each run.

```powershell
$env:ATLAS_LIVE_API='1'
$env:HF_HUB_OFFLINE='1'
uv run python -c "import os,pytest,uuid;from dotenv import dotenv_values;v=dotenv_values('.env');os.environ.update(ATLAS_TEST_NEO4J_URI=v['NEO4J_URI'],ATLAS_TEST_NEO4J_PASSWORD=v['NEO4J_PASSWORD']);raise SystemExit(pytest.main(['-q','--tb=short','--show-capture=no','-p','no:cacheprovider','--basetemp=data/verify9-'+uuid.uuid4().hex]))"
```

## Phase 8 follow-up • Docker smoke test

On Windows with Docker Desktop's Linux engine 29.10.2 and Compose v5.8.1, all four Compose services started on loopback. From the project Python environment, PostgreSQL authenticated as codeatlas against the codeatlas database, Neo4j returned 1 over authenticated Bolt, Qdrant listed zero collections on the new volume and Redis responded to PING. Neo4j needed one startup retry and passed a second connectivity check. Qdrant reported all shards ready. A live RQ SimpleWorker on a separate Redis queue completed an arithmetic job with JSON serialization and returned 42.

This verifies service connectivity and job dispatch. The incremental timings below still describe the original isolated benchmark. A full queued repository update through the four containers and an external GitHub webhook delivery remain unverified.

## Phase 8 • Controlled synchronization

[Raw results](../benchmarks/results/incremental.json) and [workload generator](../benchmarks/incremental.py). Windows, CPU MiniLM batch 16, 100 generated Python files in a separate local Git history, 300 AST chunks, temporary PostgreSQL via pgserver, persistent embedded Qdrant and an isolated local Neo4j 5.26.20 server. No generated source was executed. Each file imports another file and contains two functions. Each edit changes one numeric constant in one function. Rates refer to changed files, not changed chunks.

| Changed files | Full seconds | Incremental seconds | Speedup | Parsed | Newly embedded | Reused | Equivalent |
|---|---:|---:|---:|---:|---:|---:|---|
| 1% | 7.906 | 6.301 | 1.25× | 1 | 1 | 299/300 (99.67%) | yes |
| 5% | 8.257 | 7.220 | 1.14× | 5 | 5 | 295/300 (98.33%) | yes |
| 10% | 8.592 | 5.807 | 1.48× | 10 | 10 | 290/300 (96.67%) | yes |

One initial full build warmed the process. For each successive commit, run incremental first, read back persisted data and force a fresh full computation at that SHA. No persistent provider cache participates. Timings cover sync including snapshot, manifest, graph resolution, database writes, publication and collection of retired versions. Model loading, queue delay, Git commit creation and equivalence assertions are excluded. The full arm reuses a graph scope at the same SHA. The incremental arm transitions between different scopes. This is one ordered pair per rate with warm services. System activity and differing cleanup costs can affect timing. No monotonic latency trend or production percentile can be inferred.

The check compares the full ordered Qdrant payloads including text, terms, commit and citations, Neo4j node properties plus directed edge types, targets and confidence, and numerical vectors with absolute and relative tolerance 1e-5. The maximum absolute vector difference was below 8.2e-8. The workload verifies stored index equivalence for these edits. The test suite separately covers adds, renames, deletions, failed publication, config changes, relinking and idempotence. There is no evidence of 5× overall acceleration. This project target remains open.

To reproduce use the locked dev environment and point ATLAS_TEST_NEO4J_URI and ATLAS_TEST_NEO4J_PASSWORD at a disposable Neo4j instance in the process environment. Ensure pinned MiniLM is available. Run `uv run python benchmarks/incremental.py` from the project root. The script creates a unique generated repository under ignored data/ and only removes the managed index it created. Repeated runs leave temporary workspace files. Reproduce the tests with `uv run pytest -q` using the same Neo4j settings.

**Verification** — 60 passed in 70.21 s with one Starlette test-client AnyIO deprecation warning. Ruff lint passed, 58 files passed formatting excluding the frozen corpus and mypy checked 46 files. The real PostgreSQL, Neo4j and embedded Qdrant tests ran. FastAPI requests used TestClient. RQ ran against fakeredis with a simulated indexing failure followed by success. Live Redis, Docker Compose, public GitHub delivery and server-mode Qdrant synchronization were not tested on this host.

## Phase 7 • Matched retrieval ablation

The [20 development questions](../benchmarks/adaptive.txt) have source-file labels checked against Atlas commit c76ad293a7f19933e49d21697549e15160acc1b9. The pool builder reads 22 Python files from atlas as Git blobs. It creates 141 fixed and 223 AST chunks. Frozen source, exact in-memory Qdrant, CPU MiniLM and identical questions across arms. Each query has one or more relevant files. Duplicated files consume a rank slot and receive credit only once. Macro averages use the first five **chunks**. Complete means every labeled file occurred. These labels do not check whether the selected lines fully answer the question.

| First-pass arm | File Recall@5 | MRR@5 | nDCG@5 | Complete | Median ms |
|---|---:|---:|---:|---:|---:|
| Fixed 192/32 dense | 59.17% | .5433 | .5306 | 11/20 | 16.75 |
| AST hybrid | 67.08% | .5492 | .5515 | 12/20 | 17.91 |
| AST hybrid + BGE 20 | 71.67% | .6750 | .6580 | 14/20 | 384.11 |
| AST hybrid + routed graph | 80.83% | .7917 | .7495 | 14/20 | 29.39 |
| Routed graph + query variants | 75.83% | .7042 | .6684 | 13/20 | 37.03 |

The naive arm mirrors fixed dense retrieval on the same files. It is a new comparison and leaves Phase 1 measurements intact. The first two arms differ in both splitting and retrieval. Compare graph directly with hybrid to isolate expansion. Hybrid uses 30 per channel, RRF 60 and 20 candidates. Graph routes use up to two hops. The last arm enables all query variants. One warm sequential pass per query, fixed arm order, no retries or generation. Timings exclude loading, indexing, context assembly and CLI startup. The BGE column combines measured hybrid latency and separately timed scoring and sorting of its frozen candidates, using batch 4 FP16 on the RTX 2050. It is not an end-to-end percentile.

**Interpretation.** On 12 structural questions, graph expansion raised mean file Recall@5 from 61.81% to 84.72%. On eight ordinary questions the router used hybrid, unchanged at 75%, while fixed dense achieved 87.5%. A query about the search command's ranking dependency recovered engines.py with expansion. The graph retrieved only two of three expected files for callers of parse. Rewriting the compound rank/assemble question lost retrieval/command.py from the top five. Depth and graph fan-out can add irrelevant context. The corrected graph-only arm had no measured Recall@5 losses against hybrid in these 20 cases.

The [initial report](../benchmarks/results/adaptive-initial.json) had graph Recall@5 of 75.83%. A plural “files invoke” question was misrouted to callees. After correcting direction, [the rerun](../benchmarks/results/adaptive.json) recovered both caller files. This dataset influenced development and cannot serve as a held-out test. Neither overall answer quality nor final project targets were measured. The data does not justify universal graph expansion.

### Reproduction

Use a checkout with the pinned Git history, a disposable local Neo4j 5.26.20 instance, MiniLM and the verified BGE weights from Phase 5. Configure ATLAS_TEST_NEO4J_URI and ATLAS_TEST_NEO4J_PASSWORD in the process environment. The builder replaces only its benchmark scope. Start with the locked CPU environment. Use the optional isolated GPU overlay for the scoring process only.

```powershell
uv sync --locked
uv run python benchmarks/fetch_reranker.py
uv run python benchmarks/adaptive_pool.py
$env:PYTHONPATH = (Resolve-Path data/torch-cu126).Path
.venv\Scripts\python benchmarks/adaptive_score.py
```

For CPU scoring omit the PYTHONPATH line. The saved numbers are from the GPU run. The local pool in data/phase7.json includes code and stays ignored. Both checked-in reports contain paths, ranks and metrics without source bodies.

Verification on Windows passed 57 tests in 43.94 seconds with PostgreSQL and Neo4j enabled. Ruff lint passed, formatting checked 49 files excluding the frozen corpus, and mypy checked 39 files. A separate retrieval-only CLI smoke test on the complete committed copy returned evidence from four files in one attempt using 1,020 of 1,024 tokens. Streaming used simulated HTTP events and fake claims. No live generative model or paid API was used.

## Phase 6 • Static relationship accuracy

Run `uv run python benchmarks/graph_accuracy.py` to regenerate [the report](../benchmarks/results/graph.json). Eight short hand-written Python, JS and TS files in [the fixture](../benchmarks/graph_fixture.json) are parsed as strings. Review [the 44 directed triples](../benchmarks/graph_labels.txt) against source. Names are unique within this fixture. Each distinct source, relationship and target triple counts once, including inferred edges. No confidence calibration is measured. Unknown receiver obj.ping() has no established target. By contrast Child().execute() has a known method in the fixture, so missing it counts against recall.

| Relationship | Correct / emitted / expected | Precision | Recall |
|---|---:|---:|---:|
| CONTAINS | 8 / 8 / 8 | 100% | 100% |
| DEFINES | 16 / 16 / 16 | 100% | 100% |
| IMPORTS | 5 / 5 / 5 | 100% | 100% |
| INHERITS_FROM | 2 / 2 / 2 | 100% | 100% |
| CALLS | 6 / 6 / 7 | 100% | 85.71% |
| REFERENCES | 1 / 1 / 1 | 100% | 100% |
| TESTS | 5 / 5 / 5 | 100% | 100% |
| Micro average | 43 / 43 / 44 | 100% | 97.73% |

Precision is correct divided by emitted. Recall is correct divided by expected. Removing CONTAINS and DEFINES leaves 19/20 expected links. These are small development fixtures reviewed during implementation. No independent reviewer or real-world ground truth was available. Do not confuse relationship recall with retrieval Recall@10.

A no-checkout local copy of Atlas commit c76ad293a7f19933e49d21697549e15160acc1b9 produced 280 nodes, 622 relationships and zero reported parse errors. The manual Cypher example returned five inferred callers. Counts measure construction only. The original workspace had split Git ownership. No trust settings were relaxed.

Windows verification used checksum-verified Neo4j Community 5.26.20 with Java 21 and the pinned official Python driver. Docker was unavailable. Set ATLAS_TEST_NEO4J_URI and ATLAS_TEST_NEO4J_PASSWORD for an isolated disposable server, then run `uv run pytest -q`. The live test skips without that URI. With it set, 52 tests passed in 54.34 seconds, including live graph and PostgreSQL tests. Ruff lint passed, 43 files passed formatting excluding the frozen corpus, and mypy passed 34 files (src, tests and graph_accuracy.py).

## Phase 5 • Reranking validation

Run from the repository root in PowerShell. The first step obtains the existing pinned snapshots as plain text. The candidate builder uses only the validation split. Use a fresh shell for the optional CUDA overlay to keep the locked CPU environment unchanged.

```powershell
uv sync --locked
uv run python benchmarks/prepare.py
uv run python benchmarks/fetch_reranker.py
uv run python benchmarks/candidates.py
# Optional matching CUDA build on compatible Windows hardware
uv pip install --target data/torch-cu126 --no-deps --index-url https://download.pytorch.org/whl/cu126 torch==2.8.0+cu126
$env:PYTHONPATH = (Resolve-Path data/torch-cu126).Path
.venv\Scripts\python benchmarks/reranking.py
```

Skip the two CUDA setup lines for CPU FP32. CPU and GPU timings are not interchangeable. [BAAI's model card](https://huggingface.co/BAAI/bge-reranker-v2-m3) documents Transformers sequence classification on pairs and the potential FP16 precision trade-off. The pinned Apache-2.0 weights alone occupy 2,271,071,852 bytes on disk. Plan additional space for the tokenizer, Torch wheel, activations and runtime. No fixed GPU requirement is assumed.

**Protocol** — 60 existing Python questions over more-itertools recipes.py, 119 MiniLM AST children. Each query has one target function-name byte. Rebuild an in-memory exact Qdrant collection and BM25, fuse the first 50 from each channel with RRF constant 60, then freeze the first 50 fused hits under ignored data/. No test questions or generation. Compare identical lists with and without BGE. This differs from Phase 4 HNSW runs.

Batch size 4, longest-first pair truncation at 512 tokens, descending raw logits. The first 20 scores are shared since 20 is a batch boundary. Elapsed scoring time includes tokenization, inference and copying logits to CPU. The 50-pair measurement includes the 20-pair prefix and the remaining 30. No extrapolation. Timings exclude retrieval, sorting, assembly and cold start. They are one pass per query on a shared machine, not end-to-end service latency. The [per-query report](../benchmarks/results/reranking-validation.json) includes shared retrieval time. A rank of zero denotes absence from the candidate pool. Missing targets contribute zero at the metric cutoff.

Each arm assembles the first five ranked children using a 1,024-token cl100k_base evidence budget. Context hit means the target byte actually appeared in a citation, including via expansion. The runner reconstructs rendered evidence from the original snapshot, verifies lines and offsets, rejects overlapping ranges and recounts tokens. An inference failure aborts the measurement to avoid labeling fallback as BGE.

### Observed validation results

Verification after the Windows loader change passed 46 Pytest cases in 42.73 s. Ruff lint passed. Ruff formatting passed for 36 files excluding the frozen corpus, where ten existing fixtures would change. Strict mypy passed for 31 files covering src, tests, benchmarks/run.py and the Phase 5 scripts.

Windows, NVIDIA GeForce RTX 2050 4 GB, Torch 2.8.0+cu126, FP16. Model setup and first four pairs took 47.93 s after imports. Peak PyTorch CUDA allocation was 1,111.6 MiB, excluding driver and non-Torch allocations. Shared hybrid retrieval median was 15.89 ms in the candidate builder using the CPU environment. Zero scoring time denotes a skipped stage.

| Hybrid variant | Recall@5 | Recall@10 | MRR@10 | nDCG@10 | Added scoring p50 / p95 ms | Tokens mean / max | Context hits |
|---|---:|---:|---:|---:|---:|---:|---:|
| Original | 93.33% | 95.00% | .7588 | .8060 | 0 / 0 | 916.4 / 1023 | 55/60 |
| BGE 20 | 91.67% | 96.67% | .7544 | .8061 | 324.2 / 349.5 | 895.7 / 1019 | 55/60 |
| BGE 50 | 85.00% | 95.00% | .7412 | .7910 | 806.3 / 869.6 | 919.8 / 1018 | 51/60 |

All 180 assembled responses passed the checks, covering 722 citations. “Track the middle value as observations arrive” moved from rank 14 to 4 with BGE 20. “Sample one tuple from a Cartesian product” dropped from 1 to 12. Two top-five gains and three losses left a net loss of one. Reranking 20 improved Recall@10 by 1.67 percentage points but left context hit count unchanged. Reranking 50 allowed more competitors to displace correct hits. The measurements establish changes in ordering, not a causal explanation of model behavior. This small, single-file sample cannot establish performance on unfamiliar codebases.

## Phase 4 • Retrieval comparison

Use a dedicated Qdrant 1.15.1 server with the pinned CPU MiniLM weights. These PowerShell commands create fresh benchmark collections and regenerate the HNSW reports. With QDRANT_URL unset the script instead creates separate local exact-search reports. Server collections persist until explicitly removed.

```powershell
uv sync --locked
uv run python benchmarks/prepare.py
docker compose up -d qdrant
$env:QDRANT_URL = "http://127.0.0.1:6333"
uv run python benchmarks/retrieval.py
```

The observed run used the checksum-verified official Windows binary on loopback port 16433. The two Phase 3 splits were reused for comparison, so the TypeScript set is no longer an unseen estimate of future changes. No tuning was performed. All methods saw the same query texts, declaration labels and AST children. One relevant anchor per question means Precision@10 cannot exceed 0.1. A zero rank in JSON indicates absence from the first ten. Metrics are macro averages with missing targets scored zero.

| Corpus | Method | Recall@5 | Recall@10 | Precision@10 | MRR@10 | nDCG@10 | Median ms | p95 ms |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| Python, 60 | Dense | 96.67% | 96.67% | 9.67% | .7383 | .7952 | 31.58 | 46.02 |
| Python | BM25 | 80.00% | 88.33% | 8.83% | .5931 | .6632 | .45 | .89 |
| Python | Hybrid | 91.67% | 93.33% | 9.33% | .7553 | .7995 | 31.97 | 51.96 |
| TypeScript, 40 | Dense | 50.00% | 62.50% | 6.25% | .3484 | .4145 | 29.10 | 43.04 |
| TypeScript | BM25 | 27.50% | 32.50% | 3.25% | .1852 | .2186 | 1.16 | 2.31 |
| TypeScript | Hybrid | 35.00% | 50.00% | 5.00% | .2548 | .3127 | 29.90 | 51.84 |

Each method received a warm-up. Timed queries rotated execution order and excluded process start, corpus embedding and lexical index creation. BM25 reconstruction including payload scroll took 33.0 ms for Python and 76.1 ms for TypeScript. BM25 latency in the table is for a ready index. Hybrid used 30 candidates per channel and RRF constant 60. Dense and BM25 alone returned ten. Single-run timings on a shared Windows system are approximate.

Qdrant reported 119/119 and 393/393 indexed vectors with m=16, ef_construct=100, ef=128 and 10 KiB scan and indexing thresholds. Mean top-ten neighbor overlap versus exact search was 100% and 99.75% respectively. Exact and approximate dense relevance metrics agreed on both splits. Exact median times were 31.66 and 26.71 ms. These small corpora do not show a consistent ANN speedup.

Hybrid brought 'Transform the values in a record' from outside the dense top ten to third, with BM25 rank five. It demoted the isTruthy definition from first to eighth. See the trace walkthrough in LEARNING_LOG.md. Inspect [Python ranks](../benchmarks/results/retrieval-validation-hnsw.json) and [TypeScript ranks](../benchmarks/results/retrieval-test-hnsw.json) before generalizing. Final regression tests passed 35/35 in 29.45 s.

## Phase 3 • Declaration retrieval protocol

### Validation measurements

| Splitter | Encoder | Children | Hit@1 | Hit@5 | MRR@5 | Chunks/s | Median ms | p95 ms | Peak MiB |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Fixed | MiniLM | 91 | 31.67% | 75.00% | 0.4889 | 6.16 | 34.8 | 45.6 | 489 |
| Recursive | MiniLM | 108 | 56.67% | 95.00% | 0.7219 | 8.83 | 30.8 | 34.5 | 419 |
| AST | MiniLM | 119 | 60.00% | 96.67% | 0.7383 | 6.50 | 45.5 | 93.5 | 497 |
| AST | BGE-M3 | 119 | 60.00% | 88.33% | 0.7092 | 0.39 | 505.5 | 588.6 | 1897 |
| AST | CodeRankEmbed | 119 | 60.00% | 91.67% | 0.7247 | 1.01 | 223.6 | 290.4 | 927 |

The selector returned ATLAS_STRATEGY=ast, ATLAS_MODEL=mini and ATLAS_BATCH=4 before test evaluation. This improves top-five coverage over fixed by 13 questions, 21.67 percentage points or 28.89% relative. The lead over recursive is one question. The two larger models tied MiniLM on first-place hits and lost on ranks two to five. A model's longer maximum context cannot directly increase the information in the same short children. These measurements do not isolate the cause of any model's errors.

### Reproduction

Held-out evaluation ran once with `uv run python benchmarks/run.py ast mini --split test`. Across 49 TypeScript files, 393 children and 40 queries the selected configuration reached 9/40 first hits (22.5%), 20/40 top-five hits (50%) and 0.3300 MRR@5. Measured embedding rate was 7.15 children/s, median query time 41.5 ms, p95 51.0 ms and peak working set 505 MiB. See [the held-out records](../benchmarks/results/test-ast-mini.json). Some system activity including test and type-check processes overlapped timing runs. Times are observations, not service-level guarantees.

For example, arrayFirst and arrayAt were misses. Overload signatures and leading JSDoc can lie outside the implementation node. This could separate descriptive language from the target. The score also penalizes retrieving an overload instead of the implementation. These are hypotheses to study with a fresh split. No alternative was scored on this test. The selection is provisional and unsuited to an unconditional production rollout.

Final checks passed with 31 tests in 73.63 seconds including the PostgreSQL and original retrieval regression tests, plus Ruff lint, format and mypy across 25 Python files.

Use Python 3.12 and `uv sync --locked`. Run from the root. Download commands fetch data only. A cached MiniLM can run offline. On a fresh machine allow Hugging Face access on the first MiniLM run.

```powershell
uv run python benchmarks/prepare.py
uv run python benchmarks/fetch_weights.py code
uv run python benchmarks/fetch_weights.py bge
uv run python benchmarks/run.py fixed mini
uv run python benchmarks/run.py recursive mini
uv run python benchmarks/run.py ast mini
uv run python benchmarks/run.py ast bge
uv run python benchmarks/run.py ast code
uv run python benchmarks/select_config.py
```

The first stage fixes MiniLM. The second fixes the winning strategy (AST on this run). Select by descending validation MRR@5, breaking ties by higher Hit Rate@5, lower p95 then lower peak memory. Evaluate only the chosen pair using `uv run python benchmarks/run.py STRATEGY MODEL --split test`. Results are written to benchmarks/results by split, strategy and model. Copy those files before rerunning if keeping previous timing data.

The validation set labels 60 declarations in more-itertools/more-itertools at 38a26e64cb4527d8130cc1c64bb182cd3841946e, limited to more_itertools/recipes.py. The test set labels 40 declarations across the source tree of sindresorhus/ts-extras at ce1c164b52906b77dd76522f2c5ecef12b251087. No test rankings enter selection. Hand-authored queries were checked against source names and documentation. Each label must resolve to exactly one extracted declaration. This is not an independently judged dataset. The test changes language, domain, code style and file layout together.

Each query targets a single definition. The first child containing its name's starting UTF-8 byte in the target path counts. Rank 0 means absent from the first five. Recall@5 equals Hit Rate@5 under these single-target labels. MRR@5 averages reciprocal ranks with misses scored zero. A relevant body or expanded parent without a matching child anchor earns no credit. The protocol measures definition finding and does not score generated answers. Phase 1 file-level scores are not comparable.

All comparisons use exact in-memory Qdrant cosine retrieval, FP32 CPU inference with two Torch threads and document batches of four. Input windows share the pinned MiniLM tokenizer, a 192-token budget and 32-token overlap for fixed windows. Recursive and AST use non-overlapping boundaries. The persistent cache is off, identical document inputs within a batch request can be deduplicated. The model is warmed with one query. Throughput counts child chunks per second during embedding only. Query timings include one embedding, search and in-memory parent expansion. They exclude process startup, model loading, network, storage initialization and generation. Windows peak working set covers the process, including loaded libraries and the index. Single-run timing is sensitive to system load. No throughput or memory extrapolation to large deployments is justified.

### Model records

| Alias | Official model and revision | Dense dimensions | Input limit | License | Input |
|---|---|---:|---:|---|---|
| mini | [MiniLM](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2/tree/c9745ed1d9f207416be6d2e6f8de32d1f16199bf) | 384 | 256 | Apache-2.0 | Plain question and code, mean pooling |
| bge | [BGE-M3](https://huggingface.co/BAAI/bge-m3/tree/5617a9f61b028005a4858fdac845db406aefb181) | 1024 | 8192 | MIT | Plain question and code, dense CLS only |
| code | [CodeRankEmbed](https://huggingface.co/nomic-ai/CodeRankEmbed/tree/3c4b60807d71f79b43f3c4363786d9493691f8b1) | 768 | 8192 | MIT | Prefix questions with `Represent this query for searching relevant code: ` and leave code plain, CLS pooling |

Token limits include formatting and special tokens. Inputs beyond model limits truncate. MiniLM uses LangChain HuggingFaceEmbeddings on CPU. BGE uses Transformers XLMRobertaModel with memory-mapped weights-only loading. CodeRankEmbed's published usage enables custom model code. Atlas reads verified safetensors and implements its pinned NomicBERT forward pass locally with Torch. It does not execute Python supplied with the weights. Numerical parity with the upstream custom implementation has not been independently established. Benchmark numbers describe these local adapters.

## Phase 2 measurements on Windows, Python 3.12.10

Final verification: 26 tests passed in 38.87 seconds, including PostgreSQL insert, repeat upsert and JSON readback, Unicode ranges, malformed-file recovery, local Git and the original retrieval tests. Windows blocked pg_ctl in the restricted sandbox, so the passing suite used an authorized local process with a fresh test directory and offline MiniLM cache. Ruff lint and formatting and mypy passed across 17 files. The GitHub CLI dry run for is-stream emitted four files and no errors. Compose was not runtime-tested.

Run `uv run --locked python benchmarks/parse_speed.py`. One measured run warmed three grammars and repeatedly parsed the three small fixture files 1,000 times each. Tree construction, captures and typed symbol extraction took 0.3584 seconds for 3,000 files (8,370.8 files/s, 1.51 MiB/s). Excludes network, discovery, hashing, PostgreSQL and disk reads. Fixture sizes and line endings affect throughput. This is a microbenchmark, not a capacity estimate.

Public main branches fetched via GitHub API and codeload, analyzed in memory. Each run used a fresh process. Parse times include cold grammar setup and exclude transport and persistence. Counts include imports. No syntax errors reported. Branches can advance.

| Repository | SHA | Files | Symbols | Parse seconds |
|---|---|---:|---:|---:|
| pallets/markupsafe | 4e111271b1494995708a9e878a10829b5e10c7ba | 12 | 163 | 0.01885 |
| sindresorhus/is-stream | 7a154e620ac1c4fabacf92af64d60e6083c6a8d1 | 4 | 17 | 0.01978 |
| sindresorhus/ts-extras | ce1c164b52906b77dd76522f2c5ecef12b251087 | 97 | 588 | 0.20916 |

The unchanged Phase 1 22-question benchmark reproduced all nine metrics below. No retrieval gain is claimed from Phase 2.

## Phase 1 procedure

Run `uv sync --locked` and `uv run --locked atlas benchmark` from the root. Use the supplied corpus and queries unchanged. The command prints ranked paths and macro averages. It rebuilds a separate in-memory Qdrant index each time.

Measured twice on Windows with Python 3.12.10, CPU (two Torch threads), sentence-transformers/all-MiniLM-L6-v2 revision c9745ed1d9f207416be6d2e6f8de32d1f16199bf, normalized 384-dimensional vectors, exact cosine, 192 tokens with 32 overlap, no generator. See uv.lock for dependency versions.

| K | Recall@K | Hit Rate@K | MRR@K |
|---|---|---|---|
| 1 | 0.909091 | 0.954545 | 0.954545 |
| 3 | 1.000000 | 1.000000 | 0.977273 |
| 5 | 1.000000 | 1.000000 | 0.977273 |

Each of 24 synthetic Python files contains one two-line function. I reviewed the 22 hand-written questions against their functions. Twenty have one relevant file and two have two. Four files serve as distractors. No independent human review has been recorded. Each file produces one chunk. Labels are relative paths. All evidence spans lines 1–2.

For each question count unique relevant files among the first K chunks divided by expected files for recall. Score any match as 1 for hit rate. Score the first match as 1/rank for reciprocal rank, or 0 if absent. Average each over questions. The host extraction query ranked email.py before domain.py. Thus MRR@5 is (21 + 1/2)/22.

This small development fixture has strong lexical cues. Scores do not estimate performance on real projects, multi-chunk functions, server throughput or generation accuracy. Preserve this fixture and add a separate held-out corpus for broader claims.

## LangChain rerun

The LangChain run matched all nine values above to six decimals. The email host extraction result still ranked second. This establishes aggregate parity for these fixtures only. The pre-migration implementation and lockfile were archived locally in data/phase1-original.zip (ignored by Git). Extract to a separate folder for historical comparisons.
