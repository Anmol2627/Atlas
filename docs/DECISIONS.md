# Phase 1 decisions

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
