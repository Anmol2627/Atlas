"""Choose exclusively from validation. Never read the test result here."""

import json
from pathlib import Path
from typing import Any

root = Path("benchmarks/results")


def read(strategy: str, model: str) -> dict[str, Any]:
    data = json.loads(
        (root / f"validation-{strategy}-{model}.json").read_text(encoding="utf8")
    )
    s: dict[str, Any] = data["summary"]
    if (s["split"], s["strategy"], s["model"], s["queries"]) != (
        "validation",
        strategy,
        model,
        60,
    ):
        raise ValueError("unexpected experiment")
    return s


def key(s: dict[str, Any]) -> tuple[float, float, float, float]:
    return (s["mrr5"], s["hit5"], -s["p95_ms"], -s["peak_mib"])


strategy = max([read(s, "mini") for s in ["fixed", "recursive", "ast"]], key=key)[
    "strategy"
]
models = [read(strategy, m) for m in ["mini", "bge", "code"]]
if len({(s["commit"], s["chunks"], s["batch"], s["size"]) for s in models}) != 1:
    raise ValueError("incompatible comparisons")
choice = max(models, key=key)
print(
    json.dumps(
        {
            "ATLAS_MODEL": choice["model"],
            "ATLAS_STRATEGY": strategy,
            "ATLAS_BATCH": choice["batch"],
        }
    )
)
