# Atlas interview practice

Use a fresh terminal and a whiteboard. For each prompt explain one trade-off, identify the responsible file and demonstrate a failure case. Try the questions before reviewing the implementation.

| Subsystem | Interview prompt |
|---|---|
| Git and ingestion | Why use a commit SHA instead of a branch? How do symlinks, oversized archives and embedded secrets change the trust boundary? |
| Parsing | Show how a UTF-8 byte offset becomes a line number. Why does a syntax tree leave some references unresolved? |
| Chunking | Compare fixed windows, recursive splitting and parent expansion on a long method. When is overlap wasteful? |
| Embeddings | Derive the relation between cosine, dot product and Euclidean distance for unit vectors. What changes when you switch encoders? |
| Vector search | How do HNSW construction cost and search breadth affect recall? Why use exact search for a controlled baseline? |
| BM25 and fusion | Explain inverse document frequency and length normalization. Fuse two ranked lists using reciprocal ranks with a constant of 60. |
| Reranking | Why can a cross-encoder reorder but never recover a missing candidate? What makes batching useful? |
| Graph | Draw a dependency and a reverse impact traversal. Where must repository and commit filters apply? |
| Routing and answers | When might decomposition lose intent? How could a perfectly valid citation accompany an incorrect claim? |
| Context | How would you merge overlapping byte ranges, preserve source lines and enforce a token budget? |
| Synchronization | What happens if a worker crashes after writing new vectors but before publishing the active version? |
| API and MCP | Trace an authenticated read from a tool call to a file span. Why are discovery, authorization and invocation separate? |
| Dashboard | How do repository switches affect outstanding queries, streaming responses and cached UI data? |
| Security | Distinguish prompt injection, SSRF and path traversal. Which controls fail if an untrusted process can write to Redis? |
| Operations | Trace a slow request with correlation IDs, histograms and queue depth. Can a healthy median hide a bad p99? |
| Evaluation | Explain why tuning on a held-out repository contaminates it. Why bootstrap by project? What evidence would change your recommendation? |

## Practice exercise

Take one query with two relevant files. Write out the unique file ranking from the raw JSON, then compute Recall@5, reciprocal rank and discounted gain by hand. Compare two methods on the same row and check the first citation against the pinned commit. Find a case where a different file ranks first even though both methods achieve full recall.

## Three XYZ résumé bullets

- Raised file Recall@10 from 70.25% to 90.17% on 395 mostly generated questions across eight pinned Python repositories by combining hybrid retrieval, symbol lookup and bounded Neo4j traversal in Atlas.
- Reduced mean evidence size by 31.25% from 1,823 to 1,253 tokens per query by replacing fixed-window dense retrieval with an AST-aware adaptive pipeline under the same 2,048-token budget.
- Served 102.45 requests per second at 53.49 ms p95 with zero observed errors in a 50-user local Locust stage by caching five repeated repository searches with commit-scoped Redis keys.

[Full methods and limitations](REPORT.md) · [Generated measurements](../benchmarks/results/v1/tables.md)
