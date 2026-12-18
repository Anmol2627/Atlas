# Phase 1 architecture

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
