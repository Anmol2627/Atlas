import json
from pathlib import Path

from codeatlas.graph.build import build, scope
from codeatlas.ingestion.models import Repository
from codeatlas.ingestion.snapshot import Entries

REPO = Repository(identity="repo", branch=None, commit="1" * 40)
ROOT = Path(__file__).parents[1] / "benchmarks"


def fixture() -> Entries:
    return {
        p: t.encode()
        for p, t in json.loads((ROOT / "graph_fixture.json").read_text()).items()
    }


def test_triples() -> None:
    entries = fixture()
    graph = build(REPO, entries)
    assert graph == build(REPO, dict(reversed(list(entries.items()))))
    assert len(graph.nodes) == 25
    assert not graph.errors
    actual = set()
    for edge in graph.edges:
        a, b = edge.source, edge.target
        actual.add(
            f"{a.path if a.kind == 'File' else a.name} {edge.kind} {b.path if b.kind == 'File' else b.name}"
        )
        assert edge.inferred == (
            edge.kind in {"CALLS", "REFERENCES", "TESTS", "INHERITS_FROM"}
            or edge.kind == "IMPORTS"
            and a.language == "typescript"
        )
    expected = set((ROOT / "graph_labels.txt").read_text().splitlines())
    assert actual == expected - {"invoke CALLS execute"}
    assert not any(e.source.name == "unknown" for e in graph.edges)
    assert len({v.uid(scope(REPO)) for v in graph.nodes}) == 25
    for field in ({"identity": "other"}, {"commit": "2" * 40}):
        assert scope(REPO) != scope(REPO.model_copy(update=field))


def test_ambiguous_and_invalid() -> None:
    graph = build(
        REPO,
        {
            "a.py": b"def f(): pass",
            "b.py": b"def f(): pass",
            "app.py": b"from a import f\nfrom b import f\nf()",
            "bad.py": b"def :",
            "img.png": b"binary",
        },
    )
    assert graph.errors == ["bad.py"]
    assert not any(e.kind == "CALLS" for e in graph.edges)
    assert not any(v.path == "img.png" for v in graph.nodes)


def test_src_and_parameter_shadowing() -> None:
    graph = build(
        REPO,
        {
            "src/pkg/lib.py": b"def work(): pass",
            "main.py": b"from pkg.lib import work\ndef use(): work()\ndef skip(work): work()",
        },
    )
    assert [
        (e.source.name, e.target.name) for e in graph.edges if e.kind == "CALLS"
    ] == [("use", "work")]
    assert any(e.kind == "IMPORTS" and e.inferred for e in graph.edges)


def test_module_alias() -> None:
    graph = build(
        REPO,
        {
            "pkg/a.py": b"def go(): pass",
            "app.py": b"import pkg.a as a\ndef main(): a.go()",
        },
    )
    assert [
        (e.source.name, e.target.name) for e in graph.edges if e.kind == "CALLS"
    ] == [("main", "go")]
