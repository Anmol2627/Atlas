# Contributing to Atlas

Start with the [demo](docs/DEMO.md) and [architecture](docs/ARCHITECTURE.md). Use a trusted checkout of Anmol2627/Atlas. For a change that affects storage, public APIs or model behavior, open a design discussion first. Report security issues privately as described in [SECURITY.md](SECURITY.md).

## Local checks

Use Python 3.12, uv, Git and a dedicated development environment. Windows PowerShell commands follow.

```powershell
uv sync --locked
uv run --locked ruff check atlas tests examples benchmarks
uv run --locked ruff format --check atlas tests examples
uv run --locked mypy atlas tests examples
uv run --locked pytest -q
npm.cmd --prefix apps/web ci
npm.cmd --prefix apps/web run build
```

Use [the service guide](docs/GUIDE.md) for optional integration tests. Run these against disposable data. Use the browser smoke test only on a trusted workstation with Chrome, cached MiniLM and local services.

## Before opening a pull request

- Include one focused change, a regression test and instructions to reproduce the issue. Describe any schema, compatibility or resource impact.
- Keep the pinned baseline, raw outputs and relevance labels immutable. Use a new version for changes to the evaluation protocol. Report failures and regressions alongside improvements.
- Use typed Python and TypeScript contracts. Keep credentials, snapshots, generated environments and private logs out of changes. Review the staged diff.
- Update the changelog and relevant guides. Include the commands you ran and the outputs or reasons for skipped checks.
- Contribute only work you have permission to share under the project [MIT license](LICENSE). Do not attach third-party source archives or model weights.
