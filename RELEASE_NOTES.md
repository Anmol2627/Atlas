# Atlas 1.0.0 release candidate

[Atlas](https://github.com/Anmol2627/Atlas) is available as source for local use. These notes describe the release candidate. A stable release and hosted deployment remain pending.

## What ships

- Snapshot-based search across Python, JavaScript and TypeScript with exact identifiers, dense vectors, BM25, reciprocal rank fusion and bounded code graphs.
- Optional cross-encoder reranking, verbatim context budgets and commit-specific evidence. Read-only retrieval works without a generator.
- Staged index updates, authenticated REST v1 and eight read-only MCP tools across stdio and Streamable HTTP.
- A React dashboard, local Compose services, monitoring, repeatable experiments and an [evaluation report](docs/REPORT.md).

## Known release issue

The local Llama 3.2 1B pilot produced zero accepted symbol answers on 23 prompts. The first output line failed JSON parsing in each case. Keep generation disabled for the local demo. Adaptive p95 and incremental speedup also missed their targets. See the [technical report](docs/REPORT.md).

## Upgrade

1. Back up indexed storage and credentials using [operations](docs/OPERATIONS.md). Let existing workers finish. Queued Python callable names from the previous namespace may fail after the rename.
2. Stop running CLI processes and workers in your own terminals. On Windows an active old launcher can prevent uv from replacing it. Run `uv sync --locked --python 3.12`.
3. Update Python imports and commands to `atlas`. The web workspace moved to `apps/web`. Use `npm.cmd --prefix apps/web ci` and `npm.cmd --prefix apps/web run build`. The Docker image is `atlas:1.0.0`.
4. Keep existing database, volume, queue and monitoring identifiers and the `CODEATLAS_DATABASE_URL` variable for compatibility. Do not regenerate credentials for existing storage. Restart the server and worker using the same settings.
5. Verify readiness, check a known file and commit through both API transports, then run a small sync in a test repository. Rebuild a snapshot if old serialized jobs cannot be consumed. Avoid exposing private source externally.

## Scope

The deployment assumes a single trusted local operator and isolated storage. Search quality is workload-specific. The v1 study covers filtered Python snapshots and synthetic structural question templates. JavaScript and TypeScript support has fixture tests, without a v1 repository-wide quality estimate. Read the [reproduction guide](docs/EVALUATION.md) before reusing results. Review model and repository terms independently of the [source license](LICENSE).

Before a public release, verify the GitHub repository settings and private reporting route, review the staged public files, review hosted CI results and decide on the release tag. Keep real keys, repository bodies, model weights, generated databases and environment files out of the release.
