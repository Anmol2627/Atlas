"""Build from an exact source allowlist, even on Windows with inaccessible test caches."""

import shutil
import subprocess
import tempfile
from pathlib import Path

INPUTS = (
    "Dockerfile",
    "pyproject.toml",
    "uv.lock",
    "src/codeatlas/*.py",
    "src/codeatlas/*/*.py",
    "frontend/index.html",
    "frontend/package.json",
    "frontend/package-lock.json",
    "frontend/tsconfig.json",
    "frontend/vite.config.js",
    "frontend/public/mark.svg",
    "frontend/src/*.ts",
    "frontend/src/*.tsx",
    "frontend/src/*.css",
    "benchmarks/results/adaptive.json",
    "benchmarks/results/incremental.json",
    "benchmarks/results/graph.json",
    "benchmarks/results/retrieval-test-hnsw.json",
)


def main() -> None:
    root = Path.cwd()
    with tempfile.TemporaryDirectory(prefix="atlas-build-") as tmp:
        size = 0
        for pattern in INPUTS:
            files = sorted(root.glob(pattern))
            if not files:
                raise FileNotFoundError(pattern)
            for path in files:
                if path.resolve() != path or not path.is_file():
                    raise ValueError("only regular project sources are allowed")
                dest = Path(tmp) / path.relative_to(root)
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(path, dest)
                size += dest.stat().st_size
        print("Build context bytes", size, flush=True)
        subprocess.run(
            ["docker", "build", "--progress=plain", "-t", "codeatlas:0.11.0", tmp],
            check=True,
        )


if __name__ == "__main__":
    main()
