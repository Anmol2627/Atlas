# Reproduce the Atlas evaluation

## Inspect before running

The [release configuration](../benchmarks/configs/release.toml), [repository pins](../benchmarks/datasets/repos.json) and [395 questions](../benchmarks/datasets/questions.jsonl) were frozen in commit `2b5d6a4`. Use the repository root for all commands. Start from a trusted checkout with Git, Python 3.12 and uv. The main dependencies are in uv.lock. The loader never checks out or imports evaluated projects.

To rebuild tables from the shipped data, use a clean directory. The report works offline and does not start a service. Compare the regenerated Markdown and SVG with the originals.

```powershell
uv sync --locked
New-Item -ItemType Directory -Path data/replay
Copy-Item benchmarks/results/v1/*.json data/replay/
uv run --locked python benchmarks/runners/release.py report --output data/replay
git diff --no-index benchmarks/results/v1/tables.md data/replay/tables.md
```

## Repeat inference and service measurements

Use a dedicated local development stack. Follow the Phase 8 section of [the setup guide](GUIDE.md) for .env and the four services. This runner expects a trusted local Neo4j instance. It replaces only graph scopes named `benchmark:v1:<slug>` at the specified commit. These scopes persist for inspection. The controlled sync and load scripts create separate disposable indexes. Never point them at production. Ensure free RAM, virtual memory and disk space for multiple gigabytes of weights. Run one stage at a time.

```powershell
docker compose --profile sync --profile graph --profile metadata up -d
uv sync --locked --python 3.12
uv run python benchmarks/runners/release.py prepare
uv run python benchmarks/fetch_weights.py code
uv run python benchmarks/fetch_weights.py bge
uv run python benchmarks/fetch_reranker.py
uv run python benchmarks/runners/release.py validate
uv venv data/load-venv --python 3.12
uv pip install --python data/load-venv/Scripts/python.exe locust==2.43.3
```

The validation stage uses CPU inference. It warms the MiniLM cache for subsequent stages. For the matching Windows CUDA configuration run the following in a fresh PowerShell session with compatible NVIDIA drivers. The isolated torch directory avoids changing the locked host environment. CPU-only users can omit the first two commands and run the ablation on CPU. Timing and floating-point ties can change.

```powershell
uv pip install --target data/torch-cu126 --no-deps --index-url https://download.pytorch.org/whl/cu126 torch==2.8.0+cu126
$env:PYTHONPATH = (Resolve-Path data/torch-cu126).Path
.venv\Scripts\python benchmarks/runners/release.py ablate
```

Close the CUDA session. From a normal PowerShell session with the same trusted checkout, run the remaining stages. The load test raises the rate limit in its own process, listens only on a random loopback port and sends five repeated searches. Leave ATLAS_SUSTAINED unset for the four-stage comparison. Avoid unrelated workloads during timing.

```powershell
uv run python benchmarks/runners/release.py incremental
uv run python benchmarks/runners/release.py load
uv run python benchmarks/runners/release.py report
```

For the separate optional symbol-answer pilot, use an already downloaded llama3.2:1b model with Ollama serving only on 127.0.0.1:11434. Compare the digest returned by /api/tags with answers.json first. The stage refuses to pull models. It sends one short warmup request before timed questions. A transport error or empty model response fails the pilot instead of being scored as a model abstention. Run `uv run python benchmarks/runners/release.py answers` after ablation and regenerate the report. The selected 23 questions are the entire semantic stratum. The local adapter sends only the question, fixed instructions and assembled adaptive evidence to the loopback endpoint. No tool execution is enabled. The native [Ollama chat API](https://docs.ollama.com/api/chat) lets the pilot set [num_predict](https://docs.ollama.com/modelfile) to 128 tokens with seed 42. The exercise tests the grounding gate and model, while the production OpenAI-compatible transport is separate. Temperature zero does not ensure identical output across devices. Absence of answers.json leaves generation unmeasured.

New files go under ignored `data/repeat`. Use a new `--output` directory consistently for another trial. A partial run cannot establish final performance. A failed repository can be retried by specifying its exact slug to `benchmarks/runners/evaluate.py` with ATLAS_RESULTS set to the same output directory, the same hardware and PYTHONHASHSEED=42. Never discard failures based on relevance. Preserve all logs privately and record restarts.

## Audit trail

| Experiment | Decision |
|---|---|
| Phase 1, CLI benchmark | Preserve the 22-query synthetic baseline. Small one-chunk files make its absolute scores unsuitable for a direct comparison with repositories. |
| Ingestion and parse_speed.py | Throughput depends on snapshot selection, file filters and machine load. It cannot predict end-to-end indexing time. |
| prepare.py, run.py, select_config.py | Use 60 declaration anchors in more-itertools for model selection. The 40 ts-extras cases were previously inspected. Keep them historical. Validation ties use Hit@5, latency and process memory after MRR@5. The historical selector reads the original results directory. |
| fetch_weights.py, fetch_reranker.py | Pinned local model assets, no remote Python. The CodeRankEmbed adapter is an independent implementation. No upstream numerical parity claim. |
| retrieval.py | Server HNSW and duplicate-consuming chunk scores are a distinct experiment from exact file ranking. |
| candidates.py and reranking.py | Candidate selection used validation. A reranker cannot recover files outside its candidate pool. |
| graph_accuracy.py | Hand-labeled static fixture edges assess the extractor. Coverage of those relationships does not prove end-to-end relevance. |
| adaptive_pool.py and adaptive_score.py | Historical self-repository paths and old SHA remain intentional. The development set informed changes. Its initial and revised results stay visible. |
| incremental.py | Same commit and content, matched full rebuild, graph and vector parity. One short paired run per fraction is sensitive to order. |
| run_load.py and locustfile.py | Loopback, warm traffic, success-only latency with error counts separate. Earlier sustained throughput is a separate condition. |
| runners/ | Frozen repository-disjoint cases. Keep unsuccessful rankings, enforce file deduplication, check answer spans, measure resource use, resample repository groups. |

## Inspect one result

Use a question ID to join the corresponding JSONL row to a repository JSON row. A row holds five arms. Each lists paths ordered by first occurrence, retrieval milliseconds, context tokens, graph contributions and citation arrays. Citation fields are path, first line, last line, starting byte, exclusive ending byte and validity. Lines start at one. The top-level source pin provides the commit. Check the decoded UTF-8 slice in the local cached source against GitHub at that SHA. Raw JSON contains no repository bodies or generated prose.

The controlled benchmark seed fixes question sampling, cluster bootstrap and the Python hash seed. The load client seeds its random wait sequence after ramp-up. Thread scheduling, device kernels, random temporary IDs, cache warmth and service timing still vary. Keep the original measurements available and publish fresh runs separately.

## Verify with the live service dependencies

In a dedicated development environment with the four local services running and the MiniLM cache populated, run the commands below. The test process uses temporary repositories, an isolated queue and scoped graph records. Do not print configuration values. The coverage command measures only the main pytest process.

```powershell
uv run --locked python -c "from dotenv import dotenv_values; import os,sys,coverage; v=dotenv_values('.env'); os.environ.update(ATLAS_LIVE_API='1',ATLAS_TEST_NEO4J_URI=v['NEO4J_URI'],ATLAS_TEST_NEO4J_PASSWORD=v['NEO4J_PASSWORD'],HF_HUB_OFFLINE='1'); cov=coverage.Coverage(source=['atlas']); cov.start(); import pytest; rc=pytest.main(['-q']); cov.stop(); cov.save(); cov.report(); sys.exit(rc)"
npm.cmd --prefix apps/web run build
npm.cmd --prefix apps/web run verify
```

The browser check uses installed Chrome by default (or set `$env:ATLAS_TEST_BROWSER="msedge"` for Edge) and a real temporary Git repository. The CLI baseline can also be exercised with [the local demo](DEMO.md). The [coverage summary](../benchmarks/results/v1/coverage.json) excludes browser JavaScript, spawned workers and subprocess-only Python lines.
