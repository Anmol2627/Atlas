"""Only run against the ephemeral loopback listener owned by run_load.py."""

import json
import math
import os
import random
import time
from collections import Counter
from pathlib import Path

from locust import HttpUser, between, events, task

cases = json.loads(os.environ["ATLAS_CASES"])
start = 0.0
samples: list[float] = []
failures: Counter[str] = Counter()
modes: Counter[str] = Counter()


@events.spawning_complete.add_listener
def ready(user_count, **kwargs):
    global start
    random.seed(int(os.getenv("PYTHONHASHSEED", "42")))
    start = time.perf_counter()


@events.test_stop.add_listener
def report(environment, **kwargs):
    elapsed = time.perf_counter() - start
    samples.sort()
    n = len(samples) + sum(failures.values())
    if not start or not n:
        raise RuntimeError("empty run")
    row = dict(
        requests=n,
        seconds=round(elapsed, 3),
        rps=round(n / elapsed, 2),
        errors=dict(failures),
        error_pct=round(100 * sum(failures.values()) / n, 3),
        modes=dict(modes),
    )
    for quantile in (50, 95, 99):
        row[f"p{quantile}_ms"] = (
            round(samples[math.ceil(quantile * len(samples) / 100) - 1], 2)
            if samples
            else None
        )
    Path(os.environ["ATLAS_SAMPLE"]).write_text(json.dumps(row), encoding="utf8")


class Search(HttpUser):
    wait_time = between(0.25, 0.65)

    def on_start(self):
        if self.host != os.environ["ATLAS_LOCAL_HOST"] or not self.host.startswith(
            "http://127.0.0.1:"
        ):
            raise ValueError("expected local server")
        self.i = 0

    @task
    def search(self):
        body = cases[self.i % len(cases)]
        self.i += 1
        begin = time.perf_counter()
        with self.client.post(
            "/v1/repositories/load/search",
            name=body["mode"],
            headers={"X-API-Key": os.environ["ATLAS_READ_KEY"]},
            json=body,
            timeout=12,
            catch_response=True,
            allow_redirects=False,
        ) as response:
            if begin < start or not start:
                return
            modes[body["mode"]] += 1
            try:
                data = response.json()
                if (
                    response.status_code == 200
                    and data["repository"] == "load"
                    and data["commit"] == body["commit"]
                    and data["items"]
                ):
                    samples.append((time.perf_counter() - begin) * 1000)
                    return
            except (ValueError, KeyError, TypeError):
                pass
            failures[str(response.status_code)] += 1
            response.failure("status or scope mismatch")
