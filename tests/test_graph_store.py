"""Requires an explicitly configured disposable local Neo4j database."""

import json
import os
from pathlib import Path
from unittest.mock import Mock
from uuid import uuid4

import pytest
from neo4j import GraphDatabase

from codeatlas.graph.build import build
from codeatlas.graph.store import Store
from codeatlas.ingestion.models import Repository


def test_limits_before_io() -> None:
    driver = Mock()
    store = Store(driver, Repository(identity="repo", commit="1" * 40, branch=None))
    for depth, limit in [(0, 5), (5, 5), (1, 0), (1, 101)]:
        with pytest.raises(ValueError):
            store.query("callers", "x", depth, limit)
    with pytest.raises(ValueError):
        store.query("MATCH (n) RETURN n", "x")
    driver.session.assert_not_called()


@pytest.mark.skipif(
    not os.getenv("ATLAS_TEST_NEO4J_URI"), reason="set isolated graph test database"
)
def test_live_snapshot() -> None:
    identity = "fixture-" + uuid4().hex
    repo = Repository(identity=identity, branch=None, commit="1" * 40)
    other = repo.model_copy(update={"identity": identity + "-other"})
    later = repo.model_copy(update={"commit": "2" * 40})
    fixture = Path(__file__).parents[1] / "benchmarks/graph_fixture.json"
    graph = build(
        repo, {p: t.encode() for p, t in json.loads(fixture.read_text()).items()}
    )
    with GraphDatabase.driver(
        os.environ["ATLAS_TEST_NEO4J_URI"],
        auth=("neo4j", os.environ["ATLAS_TEST_NEO4J_PASSWORD"]),
    ) as driver:
        store = Store(driver, repo)
        outside = Store(driver, other)
        newer = Store(driver, later)
        with pytest.raises(PermissionError):
            outside.save(graph)
        with driver.session(database="neo4j") as session:
            try:
                store.save(graph)
                before = store.query("lookup", "work")
                store.save(graph)
                assert len(before) == 1 and before == store.query("lookup", "work")
                assert session.run(
                    "MATCH (n:Atlas {scope:$s}) OPTIONAL MATCH (n)-[r]->() RETURN count(distinct n),count(r)",
                    s=store.key,
                ).values() == [[25, 43]]
                assert store.query("callees", "compute")[0]["node"]["name"] == "add"
                assert store.query("callees", "compute", confirmed=True) == []
                assert (
                    store.query("dependencies", "ts/app.ts")[0]["node"]["path"]
                    == "ts/base.ts"
                )
                assert store.query("bases", "Child")[0]["node"]["name"] == "Base"
                assert (
                    store.query("references", "work")[0]["node"]["name"] == "callback"
                )
                assert store.query("tests", "work")[0]["node"]["name"] == "test_work"
                assert len(store.query("members", identity, depth=4, limit=3)) == 3
                assert any(
                    r["depth"] == 2 for r in store.query("impact", "work", depth=2)
                )
                assert store.query("lookup", "x' OR true //") == []
                for other_store, grant in [(outside, other), (newer, later)]:
                    other_store.save(build(grant, {"hidden.py": b"def hidden(): pass"}))
                    assert not store.query("lookup", "hidden")
                    session.run(
                        "MATCH (a:Atlas {scope:$s,name:'work'}),(b:Atlas {scope:$o,name:'hidden'}) CREATE (b)-[:CALLS {scope:$s,inferred:false}]->(a)",
                        s=store.key,
                        o=other_store.key,
                    ).consume()
                assert {r["node"]["name"] for r in store.query("callers", "work")} == {
                    "execute",
                    "test_work",
                }
                session.run(
                    "MATCH (a:Atlas {scope:$s,name:'compute'}),(b:Atlas {scope:$s,name:'add'}) CREATE (b)-[:CALLS {scope:$s,inferred:true}]->(a)",
                    s=store.key,
                ).consume()
                assert len(store.query("callees", "compute", depth=4)) == 2
            finally:
                session.run(
                    "MATCH (n:Atlas) WHERE n.scope IN $keys DETACH DELETE n",
                    keys=[store.key, outside.key, newer.key],
                ).consume()
