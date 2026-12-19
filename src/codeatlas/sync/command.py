import argparse
import json
import sys

from rq import SimpleWorker
from rq.serializers import JSONSerializer

from .index import identity
from .jobs import execute, forget, inspect_job, queue, service, submit


def dispatch(args: argparse.Namespace) -> None:
    if args.cmd == "worker":
        q = queue()
        SimpleWorker(
            [q],
            connection=q.connection,
            serializer=JSONSerializer,
            log_job_description=False,
        ).work()
        return
    if args.cmd == "delete-index":
        if identity(args.source) != args.confirm_repository:
            raise ValueError("Confirmation must match the exact repository identity")
        with service() as index:
            index.delete(args.source, forget)
        result = {"status": "deleted"}
    elif args.cmd == "job":
        result = inspect_job(args.job_id, args.cancel)
    elif args.enqueue:
        result = {"job": submit(args.source, full=args.full)}
    else:
        result = execute(
            args.source,
            args.full,
            lambda stage: print(
                json.dumps({"stage": stage}), file=sys.stderr, flush=True
            ),
        )
    print(json.dumps(result))
