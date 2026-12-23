# Contributing to Atlas

Start with the [demo](docs/DEMO.md) and [architecture](docs/ARCHITECTURE.md). Use a trusted checkout of Anmol2627/Atlas. For a change that affects storage, public APIs or model behavior, [open a proposal](https://github.com/Anmol2627/Atlas/issues/new/choose) first. Report security issues privately as described in [SECURITY.md](SECURITY.md).

## A first contribution

Choose a small change you can verify without an external API. Check [existing issues](https://github.com/Anmol2627/Atlas/issues) before starting.

| Task | Where to start | What to include |
|---|---|---|
| Document a confusing installation step | [Demo](docs/DEMO.md) | Your OS, the command you tried and a tested correction |
| Improve a language edge case | [Parser fixtures](tests/fixtures) and [parser tests](tests/test_ingestion.py) | A small synthetic fixture with expected symbol names, lines and byte offsets |
| Explain a failed retrieval | [Measured comparisons](benchmarks/results/v1/tables.md) | A query ID, ranked files and a hypothesis that can be checked on a separate validation set |

Fork the repository, create a topic branch from `main` and open a pull request with a focused diff. For a retrieval regression, use a new development fixture instead of changing the frozen holdout.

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
