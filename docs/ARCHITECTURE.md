# Atlas architecture

## Release layout

```mermaid
flowchart LR
    Web[apps/web] --> API[atlas/api/http.py]
    Agent --> MCP[atlas/api/mcp.py]
    API --> Scope[Grants and published commit]
    MCP --> Scope
    Scope --> Read[atlas/api/service.py]
    Read --> Search[Dense, BM25, fusion and routing]
    Search --> Q[(Qdrant)]
    Search --> G[(Neo4j)]
    Search --> Context[Source spans and optional answers]
    API --> Queue[Redis and RQ]
    Queue --> Index[atlas/sync]
    Index --> Ingest[Snapshot, Tree-sitter, chunking]
    Ingest --> V[Versioned data]
    V --> G
    V --> Q
    V --> P[(PostgreSQL head)]
    P --> Scope
```

The package lives at the repository root under `atlas/`. REST, MCP and worker entry points remain thin Python adapters in `atlas/api` and `atlas/sync`. Parsers live with ingestion, while fusion, reranking and context assembly live with retrieval. The React app builds under `apps/web`. Operational files live under `ops`, `compose.yaml` and `compose.production.yaml`. Keeping the existing service and volume identities preserves installed data. Legacy database variables, queue names and historical paths are compatibility details.

The [evaluation runner](../benchmarks/runners/release.py) calls the same splitter, LangChain embeddings and Qdrant store, lexical retriever, graph builder, router, reranker and context assembler as the application. It uses an isolated in-memory exact vector collection per strategy and repository, a benchmark-only Neo4j scope and no generation. The load stage separately exercises HTTP, permissions, storage and caching. Sampling the Python parser independently of Tree-sitter reduces coupling between labels and predictions.

A commit is the key to every join. An API request selects an authorized repository, resolves its published commit and reads evidence for that version. A query that supplies a stale commit must be rejected. A code path becomes useful to an agent only when it can identify the exact bytes the agent should inspect.


## Phase 11 • Operational boundaries

```text
loopback → HTTP limits + request ID → FastAPI or MCP → repository grant
    → bounded read pool → PostgreSQL published head FOR SHARE
    → authenticated Redis entry or Qdrant / LangChain / Neo4j → typed result
write grant → RQ JSON + request ID → worker → staged publish
Prometheus → API /metrics + internal worker:9101 → Grafana
```

For the service profile, four read threads own separate PostgreSQL connections. Shared Qdrant and Neo4j clients reuse their pools. Each read starts a new transaction. Closing the application cancels queued work, waits for running work and releases handles. Up to 64 outstanding reads can be admitted, including running work. An exhausted pool returns 503. Deadlines include waiting. Request quotas apply per process to REST v1 and HTTP MCP. Stdio uses a local authenticated process and shares read deadlines and capacity.

Only Search results are cached. The key covers a format version, canonical repository identity, alias, SHA, immutable publication collection, model specification including revision, chunking strategy and the entire validated search request. A new publication always gets a new collection even at the same SHA. Validate the grant and published SHA first. Compare the entry MAC against both its key and body, validate JSON and check alias and SHA on a hit. Redis failure falls back to the origin for search. The 60-second TTL limits logical retention. Entries contain source text. A MAC protects integrity and does not encrypt the contents. Deletion unpublishes immediately, while old entries may persist until expiry or longer in backups. Isolate the datastore and its snapshots.

The CI workflow builds only. No automatic deployment or external repository exposure. See [local operations](OPERATIONS.md) for startup, recovery and monitoring.

## Phase 10 • Browser application

```text
React + TypeScript ── same-origin fetch ── FastAPI /v1
    ├─ TanStack Query                      ├─ Workspace → PostgreSQL + RQ
    ├─ Prism preview                       ├─ Scoped reads → retrieval + graph
    ├─ React Flow                          ├─ NDJSON → evidence + checked claims
    └─ Build-time experiment summaries     └─ Operator catalog → public GitHub
```

apps/web/src/main.tsx manages navigation, credentials and snapshot selection. api.ts holds shared contracts, fetch and stream decoding. Repositories.tsx, Code.tsx, Graph.tsx and Reports.tsx own individual workflows. ui.tsx supplies native dialogs and common states. Vite loads the graph and code bundles on demand. Production FastAPI serves apps/web/dist after the API and MCP routes. Hash navigation survives a page reload.

api/dashboard.py registers only GitHub URLs validated by the existing ingestion module. An explicit operator digest controls registration. A local file stores public URLs, never tokens. A successful publication updates atlas_history in the same statement as the head. atlas_requests records enqueue times. Deletion clears history and requests. The dashboard counts supported files, non-import declarations and chunks in each authorized manifest. Polling occurs every three seconds while jobs are active and every thirty seconds otherwise. These projections deserialize manifests and query Redis, which warrants profiling before larger deployments.

The selected commit travels with search, context, graph and assistant requests. Original LangChain-backed dense retrieval and grounded generation stay on the server. Graph search combines hybrid and structural hits with reciprocal rank fusion. A browser never receives a database credential or the provider key.

## Phase 9 • Shared repository service

```text
REST /v1  ─── FastAPI ──────┐
MCP stdio ─── FastMCP ──────┼─ Service.read → Registry.authorize → PostgreSQL head
MCP /mcp/ ─── Protected ────┘                                  ├─ manifest → source
                                                               ├─ Neo4j → symbols
                                                               └─ Qdrant + BM25 → LangChain retrieval
REST lifecycle → Service.manage → scoped job/status and index operations
```

The REST adapter lives in api/http.py. The MCP adapter in api/mcp.py uses [the official Python SDK](https://github.com/modelcontextprotocol/python-sdk) and [standard transports](https://modelcontextprotocol.io/specification/latest/basic/transports). Stdio authenticates the process once at startup and authorizes each read. HTTP binds the header credential to one request using ContextVar and resets it on exit. Tool annotations help clients display capabilities. Role comparisons in api/access.py enforce permission.

The shared service checks a requested SHA against the published head under a PostgreSQL shared row lock. The reader uses the associated collection, scoped graph or filtered manifest until retrieval ends. Generation happens after the lock is released. Never mix snapshots across pages. Repository aliases select operator-configured sources. Clients cannot supply raw storage names, Cypher, URLs or local repository roots.

Per process, four read threads serve at most eight outstanding reads. A 45-second deadline bounds client waiting. Running native work can continue and hold a slot after timeout. Structured read payloads are limited to 32 KiB before SDK text copies and framing. MCP HTTP requests have a 64 KiB bound. Graph queries allow four hops. Context spans at most 100 inclusive lines. BM25 rebuilding and manifest decoding per request remain scalability costs.

Future DevAgent will act as the host, creating one MCP client session for Atlas using only read grants. Discover tools, select a declaration UID when names collide, pin the SHA, collect small cited excerpts and check inferred edges. Treat every excerpt as untrusted input. Restart on commit_changed and reduce ranges on reduce_page_or_range. No execution or mutation capability is exposed by MCP.

## Phase 8 • Publication and recovery

```text
CLI or signed GitHub push -> Redis/RQ -> repository writer lock
    -> committed snapshot + filtering -> cache lookup -> parse changed content
    -> resolve graph against current symbols -> embed missing chunks
    -> durable stage record -> Qdrant collection + Neo4j snapshot
    -> PostgreSQL head switch -> collect obsolete versions
```

Local snapshots use read-only Git plumbing and a NUL-delimited rename-aware diff. The filtered manifest is authoritative when .gitignore changes membership or history is missing. Public GitHub sources use pinned archives of the current default branch and manifest comparison. Exact-content rename inference is possible there. A rename with edits may appear as deletion plus addition. Neither path executes indexed code. Snapshot loading and hashing still inspect all files.

File artifacts use SHA-256 and language, scoped by model namespace, strategy, token size, stride and sync schema revision. A schema or tokenizer behavior change requires bumping that revision or forcing --full. The model namespace includes the pinned revision. Only the prior published manifest is cached. Identical content can move to another path with fresh citation metadata. Syntax facts carry unresolved expressions. Every cycle re-resolves them against current declarations, even for unchanged callers. BM25 terms are retained per chunk and postings are rebuilt on read from the selected collection. Empty snapshots remove all source chunks.

The PostgreSQL tables atlas_heads, atlas_versions and atlas_jobs track one current version per identity, durable staging intents and delivery IDs. Advisory locks serialize writers per repository. A current reader holds a shared head row lock across retrieval. A head switch waits for earlier readers. Readers may observe the previous complete commit during a job. Raw database access or direct collection names bypass this application contract. Each graph is commit-scoped. Rebuilding the same SHA replaces its deterministic graph in a Neo4j transaction. The head is atomic in PostgreSQL. No cross-database distributed transaction is assumed.

A failure before the switch leaves the old head readable. The next sync collects abandoned stages. A post-switch cleanup failure leaves the new version current and cleanup retryable. A long reader can cause a writer lock timeout. Host or service loss after successful publication may require --full. For latency-sensitive deployments avoid holding current reads through slow generation. The current implementation favors a simple lease. Full manifests include source and vectors in PostgreSQL, so plan for sensitive data, memory, temporary double storage and backups. Existing snapshot size bounds still apply.

Delivery handling verifies the raw body with HMAC-SHA256 before JSON parsing, accepts up to 2 MB and filters for configured public default-branch pushes. The payload never selects a checkout path. A separate delivery lock, persistent unique delivery row and RQ job ID deduplicate repeated delivery IDs. The worker reads the current HEAD after obtaining its writer lock. Active jobs check cancellation at stage and embedding-batch boundaries. Queued jobs can be cancelled. Publication already in progress may finish. Two retries and a 1,800-second RQ timeout are configured. The local SimpleWorker uses a timer on Windows. A blocked native call may delay interruption. Redis loss may require a fresh manual enqueue. A revoked job cannot publish after deletion. Disable webhook ingestion to prevent a new authorized push from indexing again.

## Phase 7 • Adaptive RAG

```text
question -> rules / optional classification -> original query and optional variants
         -> snapshot-filtered MiniLM + BM25 -> RRF
         -> optional scoped Neo4j expansion -> RRF -> optional BGE
         -> evidence assembly -> sufficiency check -> at most one wider retry
         -> retrieval JSON or LangChain claims -> checked citations
```

The CLI binds one trusted repository and SHA. A model may select an allowlisted route. It cannot produce Cypher, set filters or override the snapshot. The existing graph store checks scope at every hop. A path or language filter restricts source evidence in the join. Graph nodes map to indexed chunks by file and declaration byte. File hits contribute at most the first two chunks. One attempt uses at most two modes, two roots per mode and 20 returned edges per traversal. A graph score equals confidence divided by hop count and one-based chunk position, using 0.75 for inferred edges and 1 for confirmed edges. These are heuristic weights. RRF combines ordered lists with constant 60, then optional BGE scores candidates against the original question. The trace reports the final link's inferred flag, not certainty of an entire path.

The first pass ranks 20 candidates. Optional decomposition and synonym rewrites keep the original and cap the list at four. A retry widens to 40 and adds up to two exact symbol lookups. Empty context, missing structural evidence, absent exact symbols or insufficient lexical overlap trigger abstention after the retry. These are conservative heuristics, not an entailment model. Off-topic results remain possible. Model failures in optional routing fall back to deterministic retrieval.

A LangChain prompt, ChatOpenAI adapter and string parser handle provider calls. All retrieved source and comments are untrusted. No tools are attached. The claim gate parses one strict JSON object per line with claim, one-based source and exact quote. Byte lengths delimit fragments even if comments contain fake headers. The code checks SHA format, line range, source index and quote membership, then renders the citation from trusted metadata. Invalid output is withheld. An invalid later claim cannot retract earlier output. Citation presence and lexical matching do not establish factual entailment. Review generated answers independently. CLI startup rebuilds BM25 and scans scoped documents, which the warm benchmark excludes.

## Phase 6 • Code graph

Graph nodes share the Atlas label. The kind property distinguishes Repository, File, Class, Function and Method. The snapshot scope hashes the repository identity and commit. A stable UID hashes the scope, file path, declaration kind, name and starting byte. Branch changes do not alter identity at a fixed commit. The line and end properties are inclusive. A symbol at another commit has a different UID.

| From | Edge | To | Evidence |
|---|---|---|---|
| Repository | CONTAINS | File | Filtered Git snapshot |
| File or declaration | DEFINES | Declaration | Tree-sitter span nesting |
| File | IMPORTS | File | Unique local module path. Extensionless JS/TS and Python src layout matches are inferred |
| Caller | CALLS | Function or class | Inferred direct binding |
| Owner | REFERENCES | Symbol | Inferred simple value use |
| Class | INHERITS_FROM | Class | Inferred base binding |
| Test file or caller | TESTS | File or symbol | Inferred from name, import or call |

The LangChain SnapshotLoader filters untrusted files. First pass indexes declarations and containment. Second pass reads AST expression nodes and module-level imports without executing source. Files with syntax errors retain a file node and are listed in parse_errors. Resolution covers Python absolute and relative imports, module aliases and named imports, plus relative JS/TS named ES imports. A unique candidate is required. Direct parameter shadowing is screened conservatively.

Limitations include dynamic imports, reflection, package re-exports, CommonJS, JS default exports, tsconfig aliases, full lexical binding, runtime reassignment, inherited method dispatch, object type inference and overloaded names. Export visibility and Python import paths are not validated by a compiler. Same-name test files and imports are hints, not execution coverage. Direct calls are inferred even when unambiguous. Multiple calls between the same vertices collapse to one relationship.

The trusted host supplies a single repository and commit grant. Every read uses fixed operations, parameterized values, and scope predicates on both endpoints and the edge. Breadth-first traversal expands each UID once. Results are edge records with via UID, depth and confidence. Impact follows incoming dependencies, callers, references, inheritance, definition owners and tests. Depth is 1–4, output 1–100 rows and read transaction timeout 5 s. Fan-out may truncate results or hit timeout. The CLI is a trusted local tool. Direct database credentials and Neo4j Browser bypass the application boundary. Before multi-user exposure, derive grants from authenticated policy and keep database credentials server-side.

## Phase 5 search path

```text
Scoped LangChain documents -> dense + lexical -> RRF shortlist
   -> optional BGE query/code pairs -> stable sort -> first K
   -> parent or child -> subtract covered bytes -> count rendered evidence
   -> citations and code -> optional LangChain chat prompt
```

The scorer contract in retrieval/rerank.py returns one logit per input, preserving alignment across batches. The adapter uses Transformers directly for local safetensors, explicit device/dtype, batch boundaries and raw scores. A compressor that drops candidates would lose information needed for the original ranks and fallback. The original SearchResult keeps each channel's trace. Ties retain retrieval order. Failed inference or incomplete/nonfinite scores discard the entire scoring pass. A configuration error such as a negative batch size fails before search.

In retrieval/context.py, intervals are half-open UTF-8 byte offsets keyed by repository, commit and path. A stored AST parent (up to 16 KiB at indexing) must contain the exact child at its recorded offset. Otherwise the assembler starts with the child. It tries the uncovered pieces together and falls back to the child when the parent exceeds the remaining budget. Oversized children are skipped. Citation lines are one-based and inclusive. Newlines before each fragment shift its start line. No LLM rewrites source. Different source locations with identical text remain independently citable.

## Phase 4 • Search

Retriever.search returns SearchResult objects carrying LangChain Documents and channel contributions. Dense delegates to QdrantVectorStore with a metadata filter and search parameters. Lexical reconstructs a term-to-chunk frequency map from paginated Qdrant payloads, without fetching vectors. Symbol mode uses simple and qualified declaration names in new payloads. A per-process instance can serve repeated queries. CLI lexical searches rebuild each invocation. Scoped statistics are recomputed over eligible documents, so very large collections would benefit from a persisted index and precomputed scopes.

Hybrid runs both channels, checks filters again, merges by repository, commit, path and byte range, and orders by fused score with deterministic key ties. The trace retains ranks, original scores and RRF credits. New p4 names shorten the namespace fingerprint to 96 bits to leave room for Windows segment paths. Old p3 names remain readable.

HNSW uses a layered neighbor graph. Sparse upper layers route to a promising neighborhood. The bottom layer explores nearby vectors. m=16 controls graph connectivity and memory, ef_construct=100 sets build search breadth and hnsw_ef=128 sets query breadth. Higher breadth generally costs time and can improve neighbor recall. The optimizer indexing threshold controls when segments are indexed. The full-scan threshold lets Qdrant choose a scan for small candidate volumes. Server benchmarks use 10 KiB for both thresholds. Normal collections retain a 10000 KiB full-scan threshold. Local embedded Qdrant uses scans.

## Phase 3 • Optional optimized retrieval

build reads a Phase 2 snapshot through SnapshotLoader. Each LangChain Document carries repository, branch, commit, file hash, path and language. CodeChunker implements the Chunker protocol. It adds child byte offsets, line ranges and intersecting symbols. Nested declarations use qualified names. The common MiniLM tokenizer keeps the candidate text constant across encoders.

Fixed delegates to Phase 1. Recursive uses LangChain's language-aware recursive splitter with zero overlap and a token length callback. AST cuts at declaration boundaries and recursively splits oversized sections. Unsupported grammar or gaps fall back to text sections. The final token-window fallback uses the fixed overlap. Characters are mapped back to UTF-8 byte offsets for citation.

Only child text is embedded. For AST children build stores up to 16 KiB of parent source in the payload for lookup. Larger parents return the child with an oversized flag. This trades storage duplication for one read. Returned parents can repeat. No LLM context budget or deduplication is applied.

Provider implements LangChain Embeddings and the EmbeddingProvider protocol. CPU L2-normalized outputs use independent Qdrant cosine collections with a configuration fingerprint plus a fresh run ID. lookup rejects incompatible fingerprints. The SQLite cache under data/ is local, stores vectors and digests, and is disabled in benchmarks. Changed weights, prompts or pooling require a new namespace. Treat Qdrant payloads and cached vectors as sensitive. Phase 1 index/ask are unchanged.

## Phase 2 • Independent snapshot pipeline

GitHub API → default branch → commit SHA → in-memory codeload ZIP. Only fixed GitHub hosts, validated public IPv4 and verified TLS are used. Redirects, credentials in input and custom ports are rejected. No archive is extracted. GitHub rate limits, archive export rules and unavailable networks can affect results.

Local Git uses ls-tree and cat-file on a stable HEAD. No checkout, execution of source, build, dependency installation, links or submodules. Supply a normal trusted Git installation and local Git metadata. This CLI is for local users, not an isolation boundary for arbitrary remote callers. Worktrees with a .git file, uncommitted changes and arbitrary branch selection are outside this version.

The small-snapshot limits are 10,000 entries, 32 MiB for archive download and expanded size or selected local blobs, and 512,000 bytes per source file. SnapshotLoader uses nested .gitignore rules even for tracked files, skips hidden and dependency directories, and checks for binary, generated and likely secret material. These checks are heuristic. Files must be UTF-8. Hashes use original bytes before any newline conversion.

LangChain Documents carry source and provenance into a cached Tree-sitter grammar/query per language. One-based inclusive line ranges and zero-based half-open UTF-8 byte offsets refer to declaration nodes. Python decorators and JS export wrappers lie outside them. Imports retain statement text. Python docstrings and adjacent JSDoc are extracted as source text. Queries cover common declarations and assigned arrows, not every language construct or binding.

PostgreSQL stores one JSONB report per identity, branch and SHA in a transaction. Detached HEAD maps to an empty branch key and null in the report. A rerun replaces that snapshot report. A partial report includes file errors. Fatal failures require a fresh run. No incremental indexing, resume cursor or vector updates.

Index flow: directory → UTF-8 loader → token windows → 384-dimensional CPU embeddings → Qdrant points.
Query flow: question → same encoder → exact cosine Top-K → source excerpts → optional chat request.

The loader permits py, js, jsx, ts and tsx files up to 512000 bytes. It skips hidden entries, common generated directories, links, binary markers and unreadable inputs. Use a stable, reviewed snapshot. There is no sandbox, gitignore interpretation or credential scanner. Source can contain private information and malicious instructions.

The tokenizer supplies character offsets. A window advances by size minus overlap, stopping at the final token. Binary search counts preceding newlines for one-based inclusive line ranges. Excerpts can start mid-line or mid-word. MiniLM re-tokenizes excerpts and truncates long inputs. Long questions may also truncate.

Each batch holds up to 32 chunks. New collections use LangChain-generated point IDs. A failed upload may leave an incomplete collection. Keep the returned name with the source revision. Local mode supports one process per storage path. Server mode uses a separate store. Both store plaintext source excerpts. CLI citations are deterministic metadata. Generated statements and model citations require review.

## LangChain data flow

SourceLoader implements BaseLoader.lazy_load() and yields a Document per file. SourceSplitter extends TextSplitter and streams documents with path, start and end metadata. Encoder wraps HuggingFaceEmbeddings. The embedding adapter replaces newlines with spaces for encoding, while stored page_content preserves the source. QdrantVectorStore.add_documents embeds batches. similarity_search_with_score returns documents and cosine scores. Legacy flat payloads still use query_points with embed_query.

The optional chain runs ChatPromptTemplate | ChatOpenAI | StrOutputParser. The HTTP client targets the exact LLM_URL and only sends authorization when LLM_API_KEY is set. Avoid enabling external tracing with private data.
