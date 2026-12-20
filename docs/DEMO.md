# Demonstrate Atlas locally

## Five-minute CLI demo

Install Git, uv and Python 3.12. The first run needs network access for dependencies and MiniLM. From a trusted checkout, use PowerShell. The local Qdrant path allows the CLI to run without Docker, credentials or a generation provider.

```powershell
uv sync --locked --python 3.12
$env:QDRANT_MODE = 'local'
$env:QDRANT_PATH = 'data/demo-qdrant'
$collection = uv run --locked atlas index benchmarks/corpus
uv run --locked atlas ask $collection "Convert Fahrenheit to Celsius" -k 3
uv run --locked atlas benchmark
```

Look for `celsius.py` and verify the line range against the file. Try the email domain question. This fixture contains deliberately similar helpers. Compare which file ranks first. Each indexing run creates a new collection. Use a separate shell for the server demo so local mode cannot override the server settings.

## Dashboard and clients

Follow [the service guide](GUIDE.md) to provision the four development services and launch a worker and dashboard. For the disposable `demo` alias, use the REST and Model Context Protocol section of the guide in a separate session with the server settings. The example creates a temporary Git repository with a two-line function, grants one read key and starts a local server. After setting the session grants, use the following requests.

```powershell
$base = 'http://127.0.0.1:8000/v1/repositories/demo'
$headers = @{'X-API-Key'=$env:ATLAS_CLIENT_KEY}
Invoke-RestMethod "$base/status" -Headers $headers
Invoke-RestMethod "$base/search" -Method Post -Headers $headers -ContentType 'application/json' -Body '{"query":"cost","mode":"exact","limit":3}'
uv run python examples/mcp_client.py demo cost
uv run python examples/mcp_client.py demo cost --http
```

The SDK client discovers tools, locates the function and fetches its lines. Confirm that the SHA in each response matches the indexed snapshot. The two transports share the backend service. The app and example server both default to port 8000. Run only one at a time.

## Video script

| Time | Screen | Narration |
|---|---|---|
| 0–15 s | Local overview, credentials hidden | “I want to change a function. Where is it defined, who uses it, and which tests should I inspect?” |
| 15–35 s | Repositories, pinned revision | “Atlas reads a snapshot without executing it. This commit identifies the exact code behind every result.” |
| 35–60 s | Compare exact and hybrid search | “An identifier gives lexical search a strong clue. A description can match code through its embedding. Rank fusion combines their lists.” |
| 60–80 s | Open a caller or dependency | “These connections are static evidence. Dynamic dispatch can leave gaps. I check the cited lines before editing.” |
| 80–100 s | SDK client, tools and file response | “The same repository scope applies when an agent requests context. It receives evidence, without permission to edit the code.” |
| 100–120 s | Measured results and a failure | “Here is the comparison on frozen questions. A good rank can still point to an incomplete answer. I measure those separately.” |

Use prepared local fixtures. Hide terminals containing keys and avoid recording unreviewed source or personal paths. Show an empty result honestly if the graph has no supported edge.

## Technical blog outline

1. Start from the cost of a stale citation in an agent workflow.
2. Trace one file through Git objects, Tree-sitter ranges, parent-child chunks and normalized vector search.
3. Compare a paraphrase with an identifier. Walk through reciprocal rank fusion and a cross-encoder score.
4. Show why the graph helps a dependency query and how dynamic references fail.
5. Describe the precommitted labels and why a template-driven evaluation needs separate semantic results.
6. Reproduce the largest regression and compare latency, cache reuse and quality before recommending a default.
7. End with deployment boundaries and the next independent evaluation.
