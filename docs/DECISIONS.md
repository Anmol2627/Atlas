# Atlas decisions

## Phase 12 — comparison and release contract

| Choice | Alternative | Trade-off |
|---|---|---|
| Atlas distribution, Python imports and CLI, apps/web dashboard | Retain a second old package | One supported namespace makes installation simpler. Imports and pending jobs need migration. |
| Keep existing PostgreSQL identities, environment variable and Compose volume names | Rename persisted storage | Existing data remains accessible. Operators see legacy identifiers. |
| Use a source-derived Python oracle on eight new repositories | Recycle the TypeScript set | The split excludes prior tuning repositories. New labels favor explicit names and statically visible imports. |
| Rank distinct files from 20 chunks | Let several chunks consume separate slots | Better matches file localization. It changes the denominator compared with older declaration tasks. |
| Separate reranking and adaptive branches from hybrid | Stack all changes at once | Enables a direct comparison against hybrid. The adaptive branch still bundles routing, decomposition, exact symbol search and graph expansion. |
| Resample whole repositories | Treat each templated question as independent | Preserves within-project dependence. Eight projects give limited precision. |
| Extractive file answers and a local symbol pilot | Paid or external generation | Source support is directly checkable. Free-form correctness remains unmeasured. |

LangChain provides document, splitting, embedding and vector-store interfaces. The release harness uses explicit code for byte-range checks, repository grouping and ranking metrics because the task needs auditable labels and paired comparisons. The license is MIT for the project source. No model weights or downloaded repository archives ship in the release.


## Phase 11 • Review findings and trade-offs

| Reviewed area | Decision and remaining risk |
|---|---|
| Legacy loader, parser, snapshot, chunking and graph construction | Restrict names, links, UTF-8 sources, secrets, ignore-rule count and archive size. Read Git blobs or in-memory ZIP entries. Local roots require operator-owned stable storage. File checks cannot prevent concurrent hostile filesystem replacement. Parser resource use still depends on source complexity. |
| Embeddings, evaluation and reranking | Preserve locked revisions and Phase 1 settings. Use a CPU Torch wheel in the image. Treat local model files as trusted deployment artifacts. Only use generated local fixtures for load testing. |
| REST, dashboard and MCP | Keep one authorization layer and a server-side source registry. Cap request bodies before dispatch and bound active reads. Protect the browser key in memory and render retrieved code as text. Single-process fixed windows can allow bursts at boundaries. |
| Retrieval, graph and generation | Check repository and immutable version before lookup. Cache only signed, typed search results. Prompt injection is still possible. Keep generation disabled in the isolated stack. Never execute model output or let it provide Cypher, shell commands or grants. |
| Indexing, jobs and webhooks | JSON RQ jobs use trusted worker functions. Redis is part of the trusted computing base because RQ dispatches Python functions. Keep Redis off host ports in the production profile. Webhooks authenticate raw payloads and use the configured public source. |
| Operations | Emit low-cardinality metrics and correlated HTTP and worker events. Replace untrusted library log messages with a redaction marker in the service profile. This reduces diagnostic detail. Protect RQ job errors, private operator terminals and database logs separately. |
| Deployment and frontend | Allowlist Docker build inputs. Use an unprivileged runtime, no Docker socket, named volumes and a separate project. Provision time-series dashboards. The UI is built from the pinned npm lock. CI does not publish or deploy. |

The review was source-based with targeted regression and integration checks. It is not an external penetration test or a guarantee against undiscovered issues. Future work includes distributed trace export, shared rate limits for multiple replicas, independently isolated tenants, credential rotation drills and a tested restore.

## Phase 10 • Local React application

React with Vite avoids adding another application server to FastAPI. Next.js server rendering offered little benefit for private, interactive repository data. Tailwind utilities handle layout and CSS supplies the visual theme. Prism provides line numbers and syntax highlighting without editor workers. React Flow supports interaction and an equivalent relationship selector supports keyboard users.

We retained the single published head. A historical selection enqueues a real rebuild from retained Git history. Storing every vector collection would permit faster switching at a larger storage cost. Force-pushed or unreachable SHAs can fail. The current snapshot remains available until publication.

An operator-controlled local URL catalog fits one trusted process. Multi-worker deployments would need transactional shared registration and revocation. A browser key is held in memory and scoped on the server. Login is required again after a full reload. Dashboard operator access is distinct from repository admin unless explicitly configured together. The built-in reports contain only selected aggregate experiment data and are visible before login.

## Phase 9 • Thin protocol adapters

FastAPI supplies OpenAPI contracts. The official SDK supplies MCP discovery and invocation. Both reuse the LangChain-backed retrieval pipeline behind one checked service. A separate agent framework would duplicate the protocol and permission boundary. Only REST exposes lifecycle changes.

We chose server-registered aliases and high-entropy key digests for local deployment. This limits path selection and makes revocation a configuration change plus restart. It assumes a trusted host, protected environment and secured data stores. Public deployment needs a separate authentication and deployment review.

Keep filtered source in sync-v2 artifacts to support exact excerpts even when the working tree changes. This increases storage and requires a sync after upgrade. Reading live paths risks returning uncommitted text under a published SHA. Overlapping chunks alone cannot guarantee reconstruction. Phase 1 collections stay unchanged.

## Phase 8 • Reuse computation, publish complete versions

Store scoped manifests and one authoritative head in PostgreSQL. Staged immutable vector collections simplify deleted-file handling and rollback. In-place mutation has lower possible write cost but could mix citations from different commits during an update. Per-file cached syntax facts avoid executing source or reparsing unchanged content. Re-resolving graph targets covers callers affected by changes to other files. Keep LangChain SnapshotLoader, Document, embeddings, Qdrant reads and generation. Direct Qdrant upserts accept previously computed vectors without re-embedding unchanged code.

Use [RQ workers](https://python-rq.org/docs/workers/) with JSON serialization and a dedicated trusted Redis instance. The single-process worker supports Windows development and serial execution. It does not provide process isolation for a blocked job. [GitHub signature validation](https://docs.github.com/en/webhooks/using-webhooks/validating-webhook-deliveries) protects incoming push bodies. Treat pushes as invalidations and refresh the latest authorized public default branch. Local Git diffs and remote archive comparisons have different rename capabilities.

The initial benchmark favors keeping the correctness-first implementation while profiling full graph replacement, manifest serialization and vector uploads separately. Do not mark the final 5× acceptance target complete.

## Phase 7 • Expand on structural intent

The adaptive command defaults to scoped hybrid with deterministic graph routing. The matched graph arm improved file recall by 13.75 percentage points over hybrid for about 11.47 ms more median warm retrieval time. The small sample favors this option for structural questions. Keep unconditional query variants and BGE opt-in. The default permits one evidence-driven retry. Validate these choices again on unseen repositories before a service rollout.

Retain LangChain for documents, Qdrant, prompt composition and model streaming. Use explicit Neo4j traversal through the existing scoped store and custom RRF, retry and citation checks to keep access limits and provenance inspectable. Buffer one complete claim before emitting it. This adds first-output latency and prevents an unvalidated partial citation from reaching the user.

## Phase 6 • Scoped static graph

Reuse LangChain documents and the existing Tree-sitter parser. Use the [official Neo4j driver](https://neo4j.com/docs/python-manual/current/query-advanced/) for explicit transactions, typed fixed query modes and timeout control. Free-form model-generated Cypher could omit scope predicates. The host authorizes a repository and immutable commit before building or querying. Snapshot replacement is atomic and reproducible, but needs enough transaction memory for a full rebuild. Stable application IDs avoid depending on Neo4j internal IDs. Separate the graph from ranking until its retrieval value can be evaluated. Keep [Neo4j in an optional Docker profile](https://neo4j.com/docs/operations-manual/current/docker/introduction/) to preserve baseline workflows.

## Phase 5 • Keep hybrid as the default

Use hybrid, reranking off, top five and a 1,024-token evidence allowance when the generator has that space. Use 50 results from each channel to reproduce validation. Existing Phase 4 channel defaults remain 30. BGE 20 is the opt-in alternative for experiments prioritizing Recall@10 with a resident model. It tied the default on evidence coverage while adding 324 ms median scoring. BGE 50 reduced coverage at a higher cost. See [measurements](BENCHMARKS.md).

A standard Windows CUDA load failed with OS error 1455 under memory pressure. On Windows CUDA we instantiate the pinned classification architecture on device, check all keys and shapes and stream safetensors in blocks of at most 4,096 rows. The final block stops at the tensor boundary. Other platforms and CPU retain the standard Transformers loader. The measured run used an isolated CUDA Torch directory. No change to system paging settings or the locked CPU runtime was needed. CPU performance and cross-device score parity remain unmeasured.

## Phase 4

Keep one Qdrant collection per build. Rebuild BM25 from the same persisted child text to avoid synchronization failures. This trades startup time and memory for simplicity. Use direct Python RRF to make each vote visible. Preserve exact identifier tokens and provide declaration lookup separately. Dense remains the recommended definition-search option for the tested TypeScript corpus. Do not tune weights on the reused test split.

## Phase 3 • Controlled comparisons

Adopt AST + MiniLM with batch 4 on CPU as the local production candidate for build and lookup. Validation MRR@5 was 0.7383 versus 0.7247 for CodeRankEmbed and 0.7092 for BGE-M3 on identical children. Peak process memory stayed below 500 MiB in that run. Recursive MiniLM is a latency-oriented alternative. The validation lead is small and there is no evidence of statistical significance. Review per-repository performance and independent relevance labels before broad deployment. No held-out results were used to choose defaults.

Keep the baseline commands, original corpus and original MiniLM class available. Use LangChain Documents, RecursiveCharacterTextSplitter, Embeddings and QdrantVectorStore. Retain custom code for Tree-sitter offsets, local inference where remote Python would otherwise be required, exact target scoring, cache keys and model isolation.

Select chunk boundaries first on validation MRR@5. Reuse those boundaries for both additional models. This costs five validation runs instead of nine. It leaves interactions unmeasured, so a model could perform differently with another splitter. Commit to one pair before any held-out ranking. The two repositories are useful for detecting transfer failures but cannot establish a universal optimum.

For MiniLM, AST found 58 targets in five results, recursive found 57 and fixed found 45. The parent expansion increased mean returned bytes per five hits to about 3720 compared with 2264 for recursive. These are pre-deduplication byte counts. AST matched the take declaration first where fixed missed, while fixed found pairwise at rank three where both other strategies missed. This supports measuring both ranking and context size.

## Phase 2

Choose immutable snapshots over working-tree traversal for reliable source provenance. GitHub archives avoid checkouts but can differ from Git blobs via export attributes. Use LangChain BaseLoader for documents and native Tree-sitter queries for precise ranges and recovery. One JSONB snapshot makes idempotent writes simple. Normalized symbol tables would suit large cross-project joins. Keep retrieval unchanged until a separate experiment measures metadata benefits.

- Local Qdrant by default keeps Windows setup small. Compose offers a separate server for concurrency. Exact search trades linear scoring cost for avoiding ANN misses.
- MiniLM provides a CPU baseline. Semantic similarity can miss code-specific terms. Preserve this run before comparing code models.
- Fixed 192-token windows with 32-token overlap leave room for special tokens. Overlap repeats evidence and can crowd out distinct hits. AST boundaries are deferred.
- Independent collections prevent stale points across runs at the cost of disk usage. No automatic deletion.
- The benchmark measures file relevance using tiny single-chunk files. Include two multi-label questions to distinguish recall from hit rate. Generation stays opt-in to control disclosure and cost.

## LangChain migration

Use modular LangChain integrations and keep the original MiniLM revision, token windows, corpus and metrics. A custom splitter uses offsets to distinguish identical lines. A generic text search for each excerpt could report the wrong occurrence. Keep explicit relevance formulas to make benchmark comparisons auditable. Separate collection names distinguish new nested metadata from legacy flat payloads. Use an HTTPX-compatible OpenAI SDK for the existing full endpoint configuration.
