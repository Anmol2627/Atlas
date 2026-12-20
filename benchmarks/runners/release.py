"""Run from the repository root. Keep published measurements immutable by default."""

import argparse
import os
import subprocess
import sys
from pathlib import Path

from dotenv import load_dotenv
from sources import CFG, ROOT


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "stage",
        choices=[
            "prepare",
            "validate",
            "ablate",
            "incremental",
            "load",
            "answers",
            "report",
        ],
    )
    parser.add_argument("--output", type=Path, default=Path("data/repeat"))
    args = parser.parse_args()
    if args.stage in {"incremental", "load", "ablate"}:
        load_dotenv()
    args.output.mkdir(parents=True, exist_ok=True)
    env = dict(
        os.environ, ATLAS_RESULTS=str(args.output), PYTHONHASHSEED=str(CFG["seed"])
    )

    def run(script, *args):
        subprocess.run(
            [sys.executable, str(ROOT / (script + ".py")), *args], env=env, check=True
        )

    match args.stage:
        case "prepare":
            run("prepare")
            run("runners/sources")
            run("runners/labels")
        case "validate":
            for pair in CFG["validation"]:
                run("run", *pair.split())
        case "ablate":
            run("runners/labels")
            run("runners/evaluate")
        case "incremental":
            for key in ("NEO4J_URI", "NEO4J_PASSWORD"):
                env["ATLAS_TEST_" + key] = env[key]
            run("incremental")
        case "load":
            env["ATLAS_LOAD_REPORT"] = "load-v1.json"
            run("run_load")
        case "answers":
            run("runners/answers")
        case "report":
            run("runners/report")


if __name__ == "__main__":
    main()
