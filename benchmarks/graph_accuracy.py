"""Compare exact directed triples against a small, hand-read static fixture."""

import json
from pathlib import Path

from codeatlas.graph.build import Vertex, build
from codeatlas.ingestion.models import Repository

ROOT = Path(__file__).parent


def label(node: Vertex) -> str:
    return node.path if node.kind == "File" else node.name


def evaluate() -> dict[str, object]:
    entries = {
        p: t.encode()
        for p, t in json.loads((ROOT / "graph_fixture.json").read_text()).items()
    }
    graph = build(Repository(identity="repo", commit="1" * 40, branch=None), entries)
    assert not graph.errors
    assert len({label(n) for n in graph.nodes}) == len(graph.nodes)
    actual = {f"{label(e.source)} {e.kind} {label(e.target)}" for e in graph.edges}
    gold = set((ROOT / "graph_labels.txt").read_text().splitlines())
    metrics = {}
    for kind in ["all", *sorted({s.split()[1] for s in gold | actual})]:
        predicted = {s for s in actual if kind == "all" or s.split()[1] == kind}
        expected = {s for s in gold if kind == "all" or s.split()[1] == kind}
        correct = len(predicted & expected)
        metrics[kind] = dict(
            tp=correct,
            predicted=len(predicted),
            expected=len(expected),
            precision=correct / len(predicted) if predicted else None,
            recall=correct / len(expected) if expected else None,
        )
    return dict(
        metrics=metrics, missed=sorted(gold - actual), extra=sorted(actual - gold)
    )


if __name__ == "__main__":
    report = json.dumps(evaluate(), indent=2)
    print(report)
    (ROOT / "results/graph.json").write_text(report + "\n", encoding="utf8")
