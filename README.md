# CodeAtlas

## Phase 11 • Hardened local stack

Use [the operations guide](docs/OPERATIONS.md) for the isolated Docker installation, generated credentials, migrations, scrape checks, backup and recovery. It uses separate volumes and loopback ports. No public deployment is configured. Start Docker Desktop with Linux containers first.

```powershell
uv run --no-project --python 3.12 python ops/bootstrap.py
$stack = @('compose','--env-file','.phase11.env','-f','compose.production.yaml')
docker @stack config --quiet
uv run --no-project --python 3.12 python ops/build.py
docker @stack up -d --no-build
docker @stack ps -a
```

Use a private PowerShell terminal. Save the two displayed credentials in a password manager. Run bootstrap only once. Allow time for Neo4j, migrations, the worker and API to start. Run `uv run python ops/verify.py` after startup. Open [CodeAtlas](http://127.0.0.1:8011), [Grafana](http://127.0.0.1:3011) and [Prometheus](http://127.0.0.1:9091). The production profile enables public GitHub registration and retrieval only. The older host-development workflow below remains available. Sync existing indexes again for the updated secret policy before granting access.

To stop this stack without deleting volumes run `docker @stack stop`. Use [the benchmark guide](docs/BENCHMARKS.md) for isolated load tests against the Phase 8 development dependencies. GitHub Actions is configured in .github/workflows/ci.yml. Publication and deployment are manual.

## Phase 10 • Web dashboard

Use a trusted project checkout and the Phase 8 Docker and .env instructions below. The dashboard was tested with Node 22.19, npm 10.9, Chrome and Python 3.12. In PowerShell, start in the CodeAtlas root.

```powershell
docker compose --profile sync --profile graph --profile metadata up -d
uv sync --locked
Push-Location frontend
npm.cmd ci
npm.cmd run build
Pop-Location
uv run codeatlas worker
```

Leave the worker running. In a second private PowerShell window from the same root, run the local API and built React app.

```powershell
uv run python examples/dashboard.py
```

Open [CodeAtlas](http://127.0.0.1:8000). Select **Connect workspace** and paste the temporary operator key printed in that private terminal. Keep it out of screenshots and logs. Restarting the launcher rotates this key unless you configured ATLAS_DASHBOARD_ADMIN with the SHA-256 hex digest of a dedicated high-entropy key. The key grants management of all dashboard registrations. Existing Phase 9 keys retain their own repository permissions. Browser credentials last until reload or disconnect. Keep the service on loopback, with one API process and one trusted operator.

1. Under Repositories choose Add repository and enter a small public URL such as https://github.com/pallets/itsdangerous. Use Load branches if desired, then Start indexing. GitHub archive and API limits apply. The first run may need the embedding model download.
2. Watch the RQ stage. Queued usually means the worker is unavailable or busy. Once indexed, select Search. Try an identifier from the project. The file filter expects the complete repository-relative path.
3. In AI Assistant ask a question. Click a numbered source and expand the raw evidence. Retrieval works without an LLM. To enable generation, configure Phase 7 credentials and ATLAS_ALLOW_GENERATION=true before launch. Sending repository content to a provider requires explicit selection on the page.
4. In Knowledge Graph use Structure with a dot for the root. Select a file, choose Dependencies, then Explore from here. Try Callers on a function or Change impact on a file. Inferred edges are dashed.
5. Update index queues the selected revision. Only one snapshot per repository is live. Previously published SHAs can be reindexed if still available from Git. Delete removes indexed storage. It also unregisters dashboard URLs. Operator-provisioned aliases remain configured.

Public GitHub registrations persist under ignored data/dashboard-repositories.json. Back it up alongside the database. Avoid manually editing it while serving. GitHub branch discovery is limited to 100 branches and the revision selector shows 20 recent distinct publications since this upgrade. For local Git roots, use the Phase 9 grant setup. The browser cannot register arbitrary filesystem paths.

For frontend development run `npm.cmd run dev` from frontend with the API running. Vite proxies requests to loopback port 8000. Production builds include the experiment summaries available at build time. Rebuild after changing those files. With Chrome installed, Docker running, models cached, and frontend built, run `node verify.mjs` in frontend to exercise the real service on an ephemeral port. It creates an isolated repository and Redis queue, removes its test index and leaves diagnostics in ignored data/.

## Phase 9 • REST and Model Context Protocol

Use the Phase 8 Windows instructions below to configure the four local services and .env first. Run these commands from the trusted CodeAtlas checkout. This demo makes a disposable Git repository, publishes a snapshot and grants a fresh session key read access only to demo. Keep the shell open. Never commit the key.

```powershell
uv sync --locked
$root = Join-Path $env:TEMP ("atlas-" + [guid]::NewGuid().ToString("N"))
git init $root
Set-Content -Encoding Ascii -Path (Join-Path $root "core.py") -Value "def cost(price):","    return price * 2"
git -C $root add core.py
git -C $root commit -m "Add example price function"
uv run codeatlas sync $root
$env:ATLAS_REPOS = @{demo=$root} | ConvertTo-Json -Compress
$env:ATLAS_CLIENT_KEY = uv run python -c "import secrets; print(secrets.token_hex(32))"
$hash = uv run python -c "import hashlib,os;print(hashlib.sha256(os.environ['ATLAS_CLIENT_KEY'].encode()).hexdigest())"
$grants = @{}
$grants[$hash] = @{demo='read'}
$env:ATLAS_GRANTS = $grants | ConvertTo-Json -Compress
uv run python examples/mcp_client.py demo cost
```

The example launches `python -m codeatlas.api.mcp` via stdio. Expect eight names, a declaration in core.py and its original lines. For HTTP, start a child PowerShell that inherits the two JSON settings. Keep the raw key in the client shell only.

```powershell
Start-Process powershell.exe -ArgumentList '-NoExit','-Command','Remove-Item Env:ATLAS_CLIENT_KEY; uv run uvicorn codeatlas.api.http:create_app --factory --env-file .env --host 127.0.0.1 --port 8000'
# Wait for startup, then use the original shell
Invoke-RestMethod http://127.0.0.1:8000/ready
$base = 'http://127.0.0.1:8000/v1/repositories/demo'
$headers = @{'X-API-Key'=$env:ATLAS_CLIENT_KEY}
Invoke-RestMethod "$base/status" -Headers $headers
Invoke-RestMethod "$base/graph" -Method Post -Headers $headers -ContentType application/json -Body '{"mode":"lookup","target":"cost"}'
uv run python examples/mcp_client.py demo cost --http
```

Open [Swagger UI](http://127.0.0.1:8000/docs) or [OpenAPI JSON](http://127.0.0.1:8000/openapi.json). GET /health checks the process. GET /ready checks configuration presence and storage connectivity. Keep the HTTP service on loopback. The custom X-API-Key transport requires clients with header support and does not implement OAuth. Restart after changing grants. See [the walkthrough](docs/LEARNING_LOG.md) for client tracing.

| Under /v1/repositories/{repository} | Minimum role | Purpose |
|---|---|---|
| GET /status | read | Published SHA and optional ?job_id= for a scoped RQ job |
| POST /search, /query | read | Hybrid hits or adaptive evidence for a JSON query string field |
| POST /graph, /context | read | Mode and target, or path with inclusive start and end |
| POST /ingest, /reindex | write | Queue incremental sync or full rebuild, returning 202 and job_id |
| DELETE repository itself | admin | Remove indexed state with matching X-Confirm-Repository header |

For writes run `uv run codeatlas worker` separately with matching .env and queue. Configure distinct operator keys by adding digest entries to ATLAS_GRANTS before launch. Only operators register sources via ATLAS_REPOS using absolute Git roots or approved public GitHub URLs. Sync existing Phase 8 indexes once to populate source text. Generation requires explicit server opt-in via ATLAS_ALLOW_GENERATION=true, LLM configuration and generate=true. This can transmit evidence to the provider. Default retrieval works without an LLM.

Send the last returned commit with follow-ups. A 409 commit_changed means restart from current results. Search and graph paginate with limit 1–20 and next_offset within the first 100 candidates. Reduce page or line ranges on 413. Errors include version and error code. See [architecture](docs/ARCHITECTURE.md) for operational limits.

## Phase 8 • Synchronization on Windows

Use [Docker Desktop with Linux containers](https://docs.docker.com/desktop/setup/install/windows-install/) and its WSL 2 backend for the four services. Check free space first. If WSL is missing, install it from an Administrator PowerShell with `wsl --install --no-distribution` and restart if prompted. Otherwise use `wsl --update`. Install Docker Desktop and launch it. A separate Ubuntu distro is optional. Run the remaining commands in PowerShell from a trusted project checkout.

```powershell
docker version
docker compose version
uv sync --locked
if (!(Test-Path .env)) { Copy-Item .env.example .env }
notepad .env
```

Choose separate strong passwords for POSTGRES_PASSWORD and NEO4J_PASSWORD. Generate each independently with `uv run python -c "import secrets; print(secrets.token_hex(24))"`. Set CODEATLAS_DATABASE_URL to `postgresql://codeatlas:YOUR_POSTGRES_PASSWORD@127.0.0.1:5432/codeatlas` using the same PostgreSQL password. Set QDRANT_MODE=server, QDRANT_URL=http://127.0.0.1:6333, NEO4J_URI=bolt://127.0.0.1:7687 and REDIS_URL=redis://127.0.0.1:6379/0. Reuse existing volume credentials. Never publish .env or run compose config without --quiet in shared logs. Keep the services on loopback on a trusted machine. The Redis instance holds trusted executable job references and must be isolated from untrusted clients.

```powershell
docker compose --profile sync --profile graph --profile metadata config --quiet
docker compose --profile sync --profile graph --profile metadata up -d
docker compose --profile sync --profile graph --profile metadata ps
docker compose exec redis redis-cli ping
docker compose exec postgres pg_isready -U codeatlas
Invoke-RestMethod http://127.0.0.1:6333/readyz
```

Wait for PONG, an accepting PostgreSQL server, a ready Qdrant endpoint and Neo4j startup at http://localhost:7474. Use the same settings for reader, worker and webhook. Embedded Qdrant is suitable for one process at a time. Server mode is needed for concurrent use. Run the following against a Git checkout whose root and .git are owned by the current user. If Git rejects ownership, use a fresh owned checkout. Only committed source is indexed.

```powershell
$source = (Resolve-Path .).Path
$env:ATLAS_SYNC_REPOSITORY = uv run python -c "from pathlib import Path;print(Path.cwd().as_uri())"
uv run codeatlas sync $source
uv run codeatlas adaptive current 'Who calls `parse`?'
uv run codeatlas sync $source
```

The second sync should return unchanged unless the snapshot or configuration changed. For a public GitHub repository, use its canonical https://github.com/owner/repo URL as the source and its lowercase canonical URL as ATLAS_SYNC_REPOSITORY. This setting grants the currently published version of exactly that repository. Fixed commit grants remain separate. To repair a manually altered index, run sync with --full.

### Background jobs and webhooks

Run `uv run codeatlas worker` in one terminal. In the first terminal run

```powershell
$job = uv run codeatlas sync $source --enqueue | ConvertFrom-Json
uv run codeatlas job $job.job
```

Use `uv run codeatlas job $job.job --cancel` to request cancellation. Jobs report a stage, status and result. Terminal results expire after 24 hours. Retry an exhausted job with a new manual enqueue. Set ATLAS_WEBHOOK_REPOSITORY to one public repository URL and GITHUB_WEBHOOK_SECRET to a separate random secret for optional GitHub pushes. Run `uv run uvicorn codeatlas.sync.webhook:app --env-file .env --host 127.0.0.1 --port 8000`. Configure GitHub push events as application/json with the matching secret at /webhooks/github through a separately secured HTTPS ingress. GitHub cannot reach localhost directly. Do not publish your database ports. No remote webhook is registered automatically.

### Removing a managed index

Disable pushes for that repository first. The explicit destructive operation is `uv run codeatlas delete-index $source --confirm-repository $env:ATLAS_SYNC_REPOSITORY`. Verify the identity before running it. This removes the managed head, per-repository manifest, registered vector versions, their graph scopes, repository snapshot metadata and registered job records. It does not delete the source checkout, models, unregistered historical baseline collections or shared legacy caches. It is safe to retry interrupted cleanup. See [consistency limits](docs/ARCHITECTURE.md) and [measured speedup](docs/BENCHMARKS.md).

## Phase 7 • Adaptive retrieval

Use a trusted checkout and follow the Phase 6 setup below. Build both indexes from the same committed snapshot. In PowerShell set the trusted grant before running these commands. Use the same ATLAS_MODEL for build and search. The example assumes local Qdrant and the optional Neo4j profile.

```powershell
uv sync --locked
$env:ATLAS_GRAPH_REPOSITORY = uv run python -c "from pathlib import Path;print(Path.cwd().as_uri())"
$env:ATLAS_GRAPH_COMMIT = git rev-parse HEAD
uv run codeatlas graph build .
$collection = uv run codeatlas build .
uv run codeatlas adaptive $collection 'Who calls `parse`?' --depth 2 --budget 1024
uv run codeatlas adaptive $collection 'Where are embeddings cached?' --no-graph
uv run codeatlas adaptive $collection 'Who calls `parse` and which files import it?' --rewrite
```

Use --path or --language to narrow returned evidence. Quote exact symbols or paths with backticks in PowerShell single quotes. Choose -k 1–20, --depth 1–4 and --retries 0 or 1. Retrieval requires no chat model or API key. Without graph credentials the command still returns hybrid candidates and flags insufficient structural evidence. Missing snapshot grants fail closed. --rerank requires the Phase 5 local weights. Old ask and search commands retain their legacy generation behavior. The claim checks below apply to adaptive.

Only activate --classify, --generate or --stream if your configured LLM_URL is authorized to receive the data. Set LLM_MODEL and optional LLM_API_KEY in the ignored .env. --classify sends ambiguous questions. --generate sends the question and assembled code if the evidence gate passes. --stream enables generation and writes JSON lines with the evidence first, followed by complete validated claims. Set LLM_STREAMING=false for a server supporting only non-streamed responses. Operators must reserve prompt and output space separately and choose a matching ATLAS_CONTEXT_ENCODING.

Read [measurements](docs/BENCHMARKS.md), [trust boundaries](docs/ARCHITECTURE.md) and [practice exercises](docs/LEARNING_LOG.md).

## Phase 6 • Code knowledge graph

The graph is optional. PostgreSQL holds ingestion records, Qdrant finds semantically similar chunks, and Neo4j traces source relationships from a name or UID. Graph queries are separate from the existing retrieval benchmarks.

Run in a trusted project directory. Set a unique strong NEO4J_PASSWORD in the ignored .env before starting the graph profile. Keep the password unchanged when reusing its data volume. Docker Desktop with Linux containers or an existing local Neo4j Community 5.26.20 server works. The following PowerShell example grants access to precisely the current local repository and HEAD. The checkout and .git must be trusted and owned by the executing user. A separate owned checkout works if they differ.

```powershell
uv sync --locked
docker compose --profile graph up -d neo4j
$env:ATLAS_GRAPH_REPOSITORY = uv run python -c "from pathlib import Path;print(Path.cwd().as_uri())"
$env:ATLAS_GRAPH_COMMIT = git rev-parse HEAD
uv run codeatlas graph build .
uv run codeatlas graph lookup parse
uv run codeatlas graph callers parse --limit 10
uv run codeatlas graph callees analyze
uv run codeatlas graph dependencies src/codeatlas/ingestion/pipeline.py --depth 2
uv run codeatlas graph impact parse --depth 3 --limit 30
uv run codeatlas graph tests parse
uv run python benchmarks/graph_accuracy.py
```

Wait for Neo4j to accept connections before building. Use the canonical lowercase GitHub repository URL and exact resolved commit for remote grants. Reauthorize explicitly when HEAD changes. Build indexes committed source only. Rebuilding replaces the graph for that same snapshot in one transaction. Other snapshots remain separate. For duplicate names, pass the UID returned by lookup. Additional operations include members, bases and references. Add --confirmed to exclude inferred edges. See [manual Cypher practice](docs/LEARNING_LOG.md) and [graph limitations](docs/ARCHITECTURE.md).

## Phase 5 • Optional reranking and bounded source context

From the project root, use a collection produced by `codeatlas build` with the same embedding configuration. PowerShell example for a local Git repository with an existing commit

```powershell
uv sync --locked
uv run codeatlas build .
$collection = Read-Host "Collection name printed by build"
uv run codeatlas search $collection "Where is reciprocal rank fusion implemented?" --no-rerank --context --budget 1024
uv run python benchmarks/fetch_reranker.py
uv run codeatlas search $collection "Where is reciprocal rank fusion implemented?" --rerank --candidates 20 --dense-k 50 --sparse-k 50 -k 5 --context --budget 1024
```

BGE is opt-in. The download needs about 2.3 GB plus runtime space. Search reads local weights only. The first use of a tiktoken encoding can download its vocabulary. See [.env.example](.env.example) for defaults. CLI flags override the environment. The candidate cap must cover top-k and cannot create hits beyond those returned by the retriever. Symbol lookup always bypasses scoring.

With `--context`, read `text` for exact source, `tokens` for the evidence count, and join `citations[].rank` to `scores[].final_rank`. A score row can have no citation if it overlaps or exceeds the budget. Without context, search emits individual hits. Check stderr or the context JSON's `fallback` when rerank scores are null. Only `--generate` sends the question and bounded text to the configured chat endpoint. Confirm it is appropriate for your repository before use. Match ATLAS_CONTEXT_ENCODING to the generator and reserve room for instructions, question and response separately.

See [the validation results](docs/BENCHMARKS.md) and [practice questions](docs/LEARNING_LOG.md).

## Phase 4 • Dense, lexical and hybrid search

Run in the trusted project directory. A fresh build adds declaration keys for symbol lookup. Local mode uses exact dense search. For HNSW use the Qdrant server described below and set QDRANT_MODE=server before building.

```powershell
uv sync --locked
$index = uv run codeatlas build https://github.com/sindresorhus/ts-extras
uv run codeatlas search $index isTruthy --mode symbol --path source/is-truthy.ts
uv run codeatlas search $index "Use truthiness to narrow a value" --mode dense -k 10
uv run codeatlas search $index "Use truthiness to narrow a value" --mode bm25 -k 10
uv run codeatlas search $index "Use truthiness to narrow a value" --mode hybrid --dense-k 30 --sparse-k 30 --rrf-k 60 -k 10
```

Each line is JSON with the child document, metadata, score and channel trace. The new search command defaults to hybrid. Existing lookup stays dense and expands parents. For definition finding on the measured TypeScript subset prefer dense. Set --repository, --commit, --language and --path to exact metadata values. The repository string is a canonical GitHub URL or local file URI for build, a slug for the benchmark. Filters combine with AND. Use --exact for a reference search or --ef 128 for a server search. Sparse and symbol modes need a built collection but never initialize the embedding provider. Rebuild older collections for symbol lookup.

Read [debugging notes](docs/LEARNING_LOG.md) and [measured results](docs/BENCHMARKS.md). Commands above search current GitHub HEAD. Use the pinned benchmark for repeatability.

## Phase 3 • Code search experiments

Use Python 3.12, uv and Git. From the project root, run this PowerShell example with the small local model. No API key or Docker is required. The first run needs model downloads if the weights are absent.

```powershell
uv sync --locked
$env:ATLAS_MODEL = "mini"
$env:ATLAS_STRATEGY = "ast"
$env:ATLAS_BATCH = "4"
$index = uv run --locked codeatlas build https://github.com/sindresorhus/is-stream
uv run --locked codeatlas lookup $index "How can I identify a readable stream?" -k 3
```

Use a local Git root with committed sources in place of the HTTPS URL if preferred. The new build/lookup pair works independently of index/ask. Choose fixed, recursive or ast. Model aliases are mini, code and bge. Before using code or bge, run `uv run python benchmarks/fetch_weights.py code` or `uv run python benchmarks/fetch_weights.py bge`. All modes need the pinned MiniLM tokenizer for consistent splitting. Larger models use additional local storage. Keep the model setting the same for lookup. Build a fresh collection after changing models.

lookup emits JSON lines with the child similarity score and cited source. AST mode expands to a parent when available up to 16 KiB. Protect the local data directory. It contains source excerpts, model files and reusable embeddings. For the selection rule, measured trade-offs and reproduction steps read [the benchmark notes](docs/BENCHMARKS.md).

## Phase 2 • Git snapshot ingestion

From the trusted CodeAtlas root, install Git and Python 3.12, then run the following in PowerShell. Never run these commands from the target repository. The CLI reads .env from its current directory.

```powershell
uv sync --locked
uv run codeatlas ingest https://github.com/sindresorhus/is-stream --dry-run
uv run codeatlas ingest C:\path\to\local-git-root --dry-run
uv run python benchmarks/parse_speed.py
uv run pytest -q
```

Local input requires at least one commit and a standard .git directory. Only committed HEAD contents are read. GitHub input accepts public HTTPS repository roots and uses the default branch. Dry runs print JSON without saving. Progress and errors go to stderr. Exit 0 means complete, 2 means file errors and 1 means a fatal error. Retry after correcting the cause. Check the commit before comparing retries.

For persistence set CODEATLAS_DATABASE_URL in the ignored project .env to a PostgreSQL DSN for a database where your user can create tables. Remove --dry-run. For optional Compose set a unique POSTGRES_PASSWORD in .env and run `docker compose --profile metadata up -d postgres`. Use user and database codeatlas on 127.0.0.1 port 5432. URL-encode the password in a URI. The test suite uses a separate temporary PostgreSQL server. Run tests in a shell permitted to start local PostgreSQL.

Inspect saved snapshots with `SELECT identity, branch, commit_sha, jsonb_array_length(report->'files') FROM codeatlas_snapshots;`. Protect reports as source data. Signatures and comments can contain sensitive text. See [limits](docs/ARCHITECTURE.md).

Search a small local source tree with natural-language questions. Phase 1 returns ranked code and line references. An optional chat endpoint can summarize them.

Phase 1 uses a custom LangChain SourceLoader, a MiniLM-aware TextSplitter, HuggingFaceEmbeddings and QdrantVectorStore. Optional generation uses ChatOpenAI. Old collection names still work. New names include `_lc_`. Keep LangSmith tracing disabled for private code.

## Windows quick start

Install Git, uv and Python 3.12. From the project root in PowerShell run the following commands. The first sync downloads packages including PyTorch. The first model use needs Hugging Face access unless the pinned model is already cached.

```powershell
uv sync --locked
$collection = uv run --locked codeatlas index benchmarks/corpus
uv run --locked codeatlas ask $collection "Convert Fahrenheit to Celsius" -k 3
uv run --locked codeatlas benchmark
uv run --locked pytest -q
uv run --locked ruff check src tests
uv run --locked ruff format --check src tests
uv run --locked mypy src tests
```

For a fully cached model set `$env:HF_HUB_OFFLINE = "1"` before running. Keep the collection name for future queries. Each index creates another collection in data/qdrant. For a different reviewed directory use `uv run codeatlas index ./src --size 192 --overlap 32`. Use the same working directory to ask questions. Never run setup scripts from indexed repositories.

## Optional settings

Copy .env.example to .env in this project if needed. Environment variables override that file. Local mode needs no Docker. To use a server install Docker Desktop with the WSL2 backend, run `docker compose up -d`, set QDRANT_MODE=server and index again after the service starts. Stop it with `docker compose stop`. Keep the unprotected server on loopback.

To enable chat, configure LLM_MODEL and LLM_URL for a trusted OpenAI-compatible chat completions endpoint. Set LLM_API_KEY only if required. Add `--generate` to ask. This sends the question and retrieved code to the endpoint and could incur charges. Review the source for secrets first. Treat generated text as untrusted and check citations.

See [architecture](docs/ARCHITECTURE.md), [decisions](docs/DECISIONS.md), [benchmark](docs/BENCHMARKS.md), [learning notes](docs/LEARNING_LOG.md), [roadmap](docs/ROADMAP.md) and [changes](CHANGELOG.md).
