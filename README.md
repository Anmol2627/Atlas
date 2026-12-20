# Atlas

**Find code, follow dependencies and inspect the exact source behind an answer.** Atlas indexes Git snapshot → filtered files → Tree-sitter symbols → chunks
                                 ↓                    ↓
                               Neo4j           Qdrant + BM25
                                 └─────────┬──────────┘
                                       rank fusion
                                           ↓
                        optional rerank → cited evidence → optional answer
```powershell
uv sync --locked --python 3.12
$collection = uv run --locked atlas index benchmarks/corpus
uv run --locked atlas ask $collection "Convert Fahrenheit to Celsius" -k 3
```

Open `benchmarks/corpus/celsius.py` to check the result. The fixture makes it easy to see how rankings and source locations work. For a real repository, use the snapshot workflow in the [service guide](docs/GUIDE.md).

## Choose an interface

| Interface | Start here |
|---|---|
| Dashboard | [Local Docker stack](docs/OPERATIONS.md) on port 8011 or [host development](docs/GUIDE.md) on 8000 |
| REST | Open `/docs` on the running server. Use an API key scoped to the repository. |
| MCP | [Python client](examples/mcp_client.py) over stdio or authenticated Streamable HTTP |
| Experiments | [Reproduction instructions](docs/EVALUATION.md) and [raw outputs](benchmarks/results/v1) |

```text
Git snapshot ? filtered files ? Tree-sitter symbols ? chunks
                                 ?                    ?
                               Neo4j           Qdrant + BM25
                                 ??????????????????????
                                       rank fusion
                                           ?
                        optional rerank ? cited evidence ? optional answer
```

Atlas preserves repository and commit scope through search, graph traversal and context assembly. Static analysis can miss dynamic calls. Always check citations before acting. Only run local services on a trusted machine. Keep generation disabled unless the provider is approved to receive the source.

## Project map

- [atlas](atlas) contains ingestion, chunking, embeddings, retrieval, graph, synchronization, API, MCP, generation and evaluation.
- [apps/web](apps/web) contains the React and TypeScript dashboard.
- [benchmarks](benchmarks) contains frozen inputs, experiment drivers and results. [Tests](tests) include offline checks and opt-in service integration.
- [ops](ops) contains the container build helper, monitoring and local startup checks. [Operations](docs/OPERATIONS.md) covers backup and recovery.

Read the [decision log](docs/DECISIONS.md), [roadmap](docs/ROADMAP.md), [learning notes](docs/LEARNING_LOG.md) and [interview exercises](docs/INTERVIEW.md). See [contributing](CONTRIBUTING.md), [security](SECURITY.md) and the [MIT license](LICENSE). External models and indexed projects retain their own terms.
