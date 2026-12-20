"""Build from an exact source allowlist, even on Windows with inaccessible test caches."""

import shutil
import subprocess
import tempfile
from pathlib import Path

INPUTS = (
    "Dockerfile",
    "pyproject.toml",
    "LICENSE",
    "uv.lock",
    "atlas/*.py",
    "atlas/*/*.py",
    "apps/web/index.html",
    "apps/web/package.json",
    "apps/web/package-lock.json",
    "apps/web/tsconfig.json",
    "apps/web/vite.config.js",
    "apps/web/public/mark.svg",
    "apps/web/src/*.ts",
    "apps/web/src/*.tsx",
    "apps/web/src/*.css",
    "benchmarks/results/v1/summary.json",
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
            ["docker", "build", "--progress=plain", "-t", "atlas:1.0.0", tmp],
            check=True,
        )


if __name__ == "__main__":
    main()
