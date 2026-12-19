"""Idempotent schema upgrade under the same transaction lock as index writers."""

import os

import psycopg

from codeatlas.sync.index import setup


def main() -> None:
    with psycopg.connect(os.environ["CODEATLAS_DATABASE_URL"], connect_timeout=5) as db:
        db.execute("SELECT pg_advisory_xact_lock(588070846)")
        setup(db)


if __name__ == "__main__":
    main()
