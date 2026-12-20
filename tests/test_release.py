"""Offline contracts for the Atlas evaluation and published evidence."""

import json
import re
import runpy
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

ROOT = Path("benchmarks")
DATA = ROOT / "datasets"


def test_release_split_and_labels() -> None:
    cfg = tomllib.loads((ROOT / "configs/release.toml").read_text())
    pins = json.loads((DATA / "repos.json").read_bytes())
    cases = list(map(json.loads, (DATA / "questions.jsonl").read_bytes().splitlines()))
    assert set(cfg["test"]) == set(pins) == {q["repo"] for q in cases}
    assert set(pins).isdisjoint(
        {"more-itertools/more-itertools", "sindresorhus/ts-extras"}
    )
    assert all(re.fullmatch("[a-f0-9]{40}", x["commit"]) for x in pins.values())
    assert len(cases) == 395 == len({(q["repo"], q["query"]) for q in cases})
    assert [q["id"] for q in cases] == list(range(1, len(cases) + 1))
    assert all(q["gold"] and q["gold"] == sorted(set(q["gold"])) for q in cases)


def test_release_scoring(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.syspath_prepend(str(ROOT / "runners"))
    report = runpy.run_path(str(ROOT / "runners/report.py"))
    row = dict(
        paths=["b.py", "a.py"],
        ms=4,
        tokens=12,
        graph=0,
        citations=[["b.py", 1, 1, 0, 3, True]],
    )
    score = report["metrics"](row, ["a.py"])
    assert score["correct"] == 0 and score["supported"] == 1
    assert score["mrr"] == 0.5 and score["r5"] == 1
    assert report["metrics"]({**row, "citations": []}, ["b.py"])["correct"] == 0
    for patch in ({"tokens": 2049}, {"paths": ["a.py", "a.py"]}, {"ms": float("nan")}):
        with pytest.raises(ValueError):
            report["metrics"]({**row, **patch}, ["a.py"])
    rows = [
        dict(repo=r, fixed={"r10": 0.5}, ast={"r10": 0.75})
        for r in report["CFG"]["test"]
    ]
    assert report["interval"](rows, "ast") == [25, 25]


def test_independent_labels(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.syspath_prepend(str(ROOT / "runners"))
    tasks = runpy.run_path(str(ROOT / "runners/labels.py"))["tasks"]
    files = {
        "src/pkg/core.py": "class Price: pass",
        "src/pkg/ui.py": "from .core import Price",
        "tests/test_fee.py": "from pkg.core import Price\nPrice()",
    }
    labels = {k: set(gold) for k, _, gold in tasks(files)}
    assert labels["tests"] == {"tests/test_fee.py"}
    assert labels["dependencies"] == labels["symbol"] == {"src/pkg/core.py"}
    assert labels["cross_file"] == set(files)


def test_symbol_support_is_separate_from_correctness(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.syspath_prepend(str(ROOT / "runners"))
    runner = runpy.run_path(str(ROOT / "runners/answers.py"))
    from atlas.retrieval.context import Citation, Evidence

    code = "def amount(): return 2"
    cite = Citation(
        repository="fixture",
        commit="b" * 40,
        path="utils.py",
        start=1,
        end=1,
        start_byte=0,
        end_byte=len(code),
        rank=1,
    )
    evidence = Evidence(citations=[cite], text=cite.label + "\n" + code, tokens=10)
    diagnose = runner["diagnose"]
    refusal = runner["ABSTAIN"]
    assert diagnose("No JSON", evidence, refusal) == "invalid_json_line"
    assert diagnose("{}", evidence, refusal) == "invalid_schema"
    assert (
        diagnose('{"source":1,"quote":"else","claim":"amount"}', evidence, refusal)
        == "invalid_quote"
    )
    score = runner["score"](evidence, "amount " + cite.label, "fee")
    assert score["supported"] and not score["correct"]
    score = runner["score"](evidence, "fee " + cite.label, "fee")
    assert score["correct"] and not score["supported"]
    assert not runner["score"](evidence, runner["ABSTAIN"], "fee")["cited"]


def test_published_tables_replay_offline(tmp_path: Path) -> None:
    results = ROOT / "results/v1"
    for raw in results.glob("*.json"):
        if raw.name != "summary.json":
            shutil.copyfile(raw, tmp_path / raw.name)
    subprocess.run(
        [
            sys.executable,
            "benchmarks/runners/release.py",
            "report",
            "--output",
            str(tmp_path),
        ],
        check=True,
        timeout=60,
    )
    for name in ("summary.json", "tables.md", "recall.svg"):
        assert (results / name).read_text(encoding="utf8") == (
            tmp_path / name
        ).read_text(encoding="utf8")
