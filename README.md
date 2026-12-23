# Atlas

[![Atlas CI](https://github.com/Anmol2627/Atlas/actions/workflows/ci.yml/badge.svg)](https://github.com/Anmol2627/Atlas/actions/workflows/ci.yml)
[![License MIT](https://img.shields.io/badge/license-MIT-2563eb)](LICENSE)
[![Python 3.12](https://img.shields.io/badge/python-3.12-3776AB)](pyproject.toml)

**Find the code behind a question, trace its dependencies and open the exact lines at a pinned Git commit.** Atlas runs locally and exposes the same repository intelligence to developers through a dashboard and to coding agents through REST and eight read-only MCP tools.

[Quick demo](#try-it-locally) · [Dashboard](docs/GUIDE.md) · [MCP client](examples/mcp_client.py) · [Technical report](docs/REPORT.md) · [Contribute](CONTRIBUTING.md)

![Atlas dashboard with code search, knowledge graph and development benchmark panels](docs/assets/overview.png)

*The overview shows historical development experiments. The Benchmarks page includes a separate v1 comparison.*

## Try it locally

Use Git, [uv](https://docs.astral.sh/uv/), and Python 3.12. The first run downloads dependencies and the pinned MiniLM model. This example uses embedded Qdrant and works without Docker or an LLM key.

```powershell
git clone https://github.com/Anmol2627/Atlas.git
cd Atlas
uv sync --locked --python 3.12
$collection = uv run --locked atlas index benchmarks/corpus
uv run --locked atlas ask $collection "Convert Fahrenheit to Celsius" -k 3
```

The first result should point to [celsius.py, lines 1–2](benchmarks/corpus/celsius.py#L1-L2).

```python
def celsius(fahrenheit):
    return (fahrenheit - 32) * 5 / 9
```

Try `uv run --locked atlas benchmark` to run the 22-question smoke test. For a real Git repository, follow the [snapshot and service guide](docs/GUIDE.md). Keep servers on a trusted local machine.

## How Atlas answers a repository question

Suppose you need to change a function. A text search can find the declaration. You also want to know which files import it and where to look for tests.

1. **Index a revision.** Atlas reads Git objects or a bounded GitHub archive, filters source files and parses Python, JavaScript and TypeScript with Tree-sitter. It never needs to run the target project's build.
2. **Find candidates.** MiniLM and Qdrant match descriptions. BM25 matches identifiers. Reciprocal rank fusion combines the lists. Exact symbol lookup is available separately.
3. **Follow relationships.** The adaptive router can expand a query through Neo4j to inspect callers, imports and tests. Dynamic dispatch and aliases can leave gaps.
4. **Check the evidence.** The context assembler removes overlap, preserves source ranges and respects a token budget. Always verify the commit and lines before editing.

| Interface | How to start |
|---|---|
| Dashboard | [Docker Compose](docs/OPERATIONS.md) on port 8011 or [host development](docs/GUIDE.md) on port 8000 |
| REST | Open `/docs` on the running server and use a repository-scoped API key |
| MCP | Run the [example client](examples/mcp_client.py) over stdio or authenticated Streamable HTTP using the [demo instructions](docs/DEMO.md) |
| Architecture | Explore the [data flow](docs/ARCHITECTURE.md) and [design decisions](docs/DECISIONS.md) |

## What we measured

The [v1 evaluation](benchmarks/results/v1/tables.md) compared the same 395 questions across eight pinned Python repositories. It included 23 hand-written semantic prompts and 372 source-derived structural and identifier questions. The results below measure file localization on this workload.

| Method | File Recall@10 | MRR@10 | Retrieval p95 |
|---|---:|---:|---:|
| Fixed windows + dense | 70.25% | 0.527 | 224 ms |
| AST + hybrid | 74.98% | 0.619 | 387 ms |
| Hybrid + reranker | 76.52% | 0.683 | 945 ms |
| Adaptive graph retrieval | 90.17% | 0.788 | 613 ms |

Dependency questions accounted for much of the gain. On the 23 semantic questions, adaptive and fixed-window retrieval both found the expected file in 21 cases. **Use retrieval-only mode for the demo.** The local 1B model failed the strict answer format on all 23 prompts. Valid source spans alone cannot establish answer quality.

[Inspect the raw runs](benchmarks/results/v1) · [Reproduce the tables offline](docs/EVALUATION.md) · [Read the failure analysis](docs/REPORT.md#failure-analysis)

## Help improve Atlas

Start with the [contribution guide](CONTRIBUTING.md) for small tasks and local checks. Reports with a minimal example, an expected file and a pinned public commit are especially useful. Report sensitive problems [privately](SECURITY.md).

[Anmol2627](https://github.com/Anmol2627) created and maintains Atlas. Development uses AI coding assistance. See the [roadmap](docs/ROADMAP.md), [changelog](CHANGELOG.md) and [release notes](RELEASE_NOTES.md).

Atlas is available under the [MIT license](LICENSE). Model weights and indexed repositories retain their own terms.
