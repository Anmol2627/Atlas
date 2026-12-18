import json
import os
import sys

from .pipeline import analyze, save
from .snapshot import snapshot


def event(**values: object) -> None:
    print(json.dumps(values), file=sys.stderr, flush=True)


def ingest(source: str, dry_run: bool) -> int:
    stage = "snapshot"
    try:
        event(stage=stage)
        repo, entries = snapshot(source)
        stage = "parse"
        event(stage=stage, total_entries=len(entries), commit=repo.commit)
        report = analyze(
            repo, entries, lambda i, p: event(stage="parse", file=i, path=p)
        )
        if not dry_run:
            stage = "postgres"
            dsn = os.getenv("CODEATLAS_DATABASE_URL")
            if not dsn:
                raise ValueError("missing_database_url")
            save(report, dsn)
        event(
            stage="complete",
            files=len(report.files),
            errors=len(report.errors),
            saved=not dry_run,
        )
        print(report.model_dump_json(ensure_ascii=True))
        return 2 if report.errors else 0
    except Exception as exc:
        message = str(exc)
        code = (
            message
            if type(exc) is ValueError
            and message.replace("_", "").isalnum()
            and len(message) < 60
            else type(exc).__name__
        )
        event(stage=stage, error=code)
        return 1
