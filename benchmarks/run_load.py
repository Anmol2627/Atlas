"""Reproduce staged measurements using a newly generated disposable repository."""

import hashlib
import json
import logging
import os
import platform
import secrets
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from uuid import uuid4

import httpx
import psutil
import uvicorn
from dotenv import load_dotenv

from atlas.api.access import Registry
from atlas.api.http import create_app
from atlas.api.service import Service
from atlas.sync import jobs


def main() -> None:
    load_dotenv(".env")
    os.environ.update(
        ATLAS_QUEUE="load-" + uuid4().hex,
        ATLAS_MODEL="mini",
        ATLAS_STRATEGY="ast",
        ATLAS_RATE_PER_MINUTE="60000",
        HF_HUB_OFFLINE="1",
        ATLAS_CACHE_SECRET="",
    )
    logging.disable(logging.WARNING)
    runner = Path("data/load-venv") / (
        "Scripts/python.exe" if sys.platform == "win32" else "bin/python"
    )
    if not runner.is_file():
        raise RuntimeError("install the load environment first")
    root = Path(tempfile.mkdtemp(dir="data", prefix="load-")).resolve()
    for i in range(30):
        (root / f"module_{i}.py").write_text(
            f"def discount_{i}(price):\n    return price * {i}/100\n\ndef checkout_{i}(price):\n    return price - discount_{i}(price)\n",
            encoding="utf8",
        )
    for args in (
        ["init"],
        ["add", "."],
        ["commit", "-m", "Disposable checkout fixture"],
    ):
        subprocess.run(
            [
                "git",
                "-c",
                "user.name=Fixture",
                "-c",
                "user.email=test@example.invalid",
                "-c",
                "commit.gpgsign=false",
                "-c",
                "core.hooksPath=" + os.devnull,
                *args,
            ],
            cwd=root,
            check=True,
            capture_output=True,
        )
    key = secrets.token_hex(32)
    core = Service(
        Registry(
            repositories={"load": str(root)},
            grants={hashlib.sha256(key.encode()).hexdigest(): {"load": "read"}},
        )
    )
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    host = "http://127.0.0.1:" + str(listener.getsockname()[1])
    server = uvicorn.Server(
        uvicorn.Config(create_app(core), access_log=False, log_config=None)
    )
    thread = threading.Thread(
        target=server.run, kwargs={"sockets": [listener]}, daemon=True
    )
    process = psutil.Process()
    rows = []
    info = dict(
        os=platform.platform(),
        cpu=platform.processor(),
        logical_cpus=psutil.cpu_count(),
        ram_bytes=psutil.virtual_memory().total,
        python=sys.version.split()[0],
        locust="2.43.3",
        files=30,
        stages=rows,
    )
    report = os.getenv("ATLAS_LOAD_REPORT", "load-repeat.json")
    if (
        not report.startswith("load")
        or not report.endswith(".json")
        or Path(report).name != report
    ):
        raise ValueError("Use a local load*.json filename")
    output = Path(os.getenv("ATLAS_RESULTS", "benchmarks/results")) / report
    sustained = os.getenv("ATLAS_SUSTAINED") == "1"
    durations = 120 if sustained else 25
    info["stage_duration_s"] = durations
    try:
        result = jobs.execute(str(root))
        info.update(chunks=result["chunks"], commit=result["commit"])
        cases = [
            dict(mode=mode, query=q, limit=3, commit=result["commit"])
            for mode, q in [
                ("hybrid", "calculate checkout price"),
                ("sparse", "discount_7"),
                ("exact", "checkout_4"),
                ("dense", "calculate a discount"),
                ("graph", "Who calls discount_3?"),
            ]
        ]
        thread.start()
        for _ in range(100):
            if server.started:
                break
            time.sleep(0.1)
        for users, cached in (
            [(50, True)]
            if sustained
            else [(10, False), (10, True), (25, True), (50, True)]
        ):
            for _ in range(75):
                if psutil.virtual_memory().available >= 450 * 1024**2:
                    break
                time.sleep(1)
            print(
                "stage",
                users,
                cached,
                "available MiB",
                psutil.virtual_memory().available >> 20,
                flush=True,
            )
            if psutil.virtual_memory().available < 450 * 1024**2:
                info["stop"] = "low available memory"
                output.write_text(json.dumps(info, indent=2) + "\n", encoding="utf8")
                break
            if cached and not os.environ["ATLAS_CACHE_SECRET"]:
                os.environ["ATLAS_CACHE_SECRET"] = secrets.token_hex(32)
            for body in cases:
                response = httpx.post(
                    host + "/v1/repositories/load/search",
                    json=body,
                    headers={"X-API-Key": key},
                    timeout=55,
                    trust_env=False,
                )
                if not response.is_success or not response.json()["items"]:
                    raise RuntimeError((response.status_code, body["mode"]))
            sample = root.parent / ("sample-" + uuid4().hex + ".json")
            env = {
                k: v
                for k, v in os.environ.items()
                if k.upper()
                in {
                    "SYSTEMROOT",
                    "PATH",
                    "USERPROFILE",
                    "WINDIR",
                    "TEMP",
                    "TMP",
                    "HOME",
                    "APPDATA",
                    "LOCALAPPDATA",
                }
            }
            env.update(
                ATLAS_SAMPLE=str(sample),
                ATLAS_LOCAL_HOST=host,
                ATLAS_READ_KEY=key,
                ATLAS_CASES=json.dumps(cases),
                NO_PROXY="127.0.0.1",
            )
            peak = 0
            with (
                (root.parent / "locust.log").open("a") as log,
                subprocess.Popen(
                    [
                        str(runner),
                        "-m",
                        "locust",
                        "-f",
                        "benchmarks/locustfile.py",
                        "--headless",
                        "-H",
                        host,
                        "-u",
                        str(users),
                        "-r",
                        "10",
                        "-t",
                        f"{durations}s",
                        "--only-summary",
                        "--skip-log-setup",
                    ],
                    env=env,
                    stdout=log,
                    stderr=log,
                ) as child,
            ):
                while child.poll() is None:
                    peak = max(peak, process.memory_info().rss)
                    time.sleep(0.25)
            row = json.loads(sample.read_text(encoding="utf8"))
            row.update(users=users, cached=cached, peak_rss_mib=round(peak / 2**20, 1))
            rows.append(row)
            output.write_text(json.dumps(info, indent=2) + "\n", encoding="utf8")
            print(row, flush=True)
            if cached and row["error_pct"] > 10:
                break
    finally:
        server.should_exit = True
        if thread.is_alive():
            thread.join(60)
        with jobs.service() as index:
            index.delete(str(root), jobs.forget)


if __name__ == "__main__":
    main()
