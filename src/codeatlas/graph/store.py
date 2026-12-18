"""Only fixed graph operations are exposed. The host supplies the trusted scope."""

from dataclasses import asdict
from itertools import batched
from typing import Any

from neo4j import Driver, Transaction

from codeatlas.ingestion.models import Repository

from .build import Graph, scope

RELATIONS = (
    "CONTAINS",
    "DEFINES",
    "IMPORTS",
    "CALLS",
    "REFERENCES",
    "INHERITS_FROM",
    "TESTS",
)
MODES = {
    "callers": (True, ("CALLS",)),
    "callees": (False, ("CALLS",)),
    "dependencies": (False, ("IMPORTS",)),
    "impact": (
        True,
        ("CALLS", "IMPORTS", "REFERENCES", "INHERITS_FROM", "TESTS", "DEFINES"),
    ),
    "tests": (True, ("TESTS",)),
    "members": (False, ("CONTAINS", "DEFINES")),
    "references": (True, ("REFERENCES",)),
    "bases": (False, ("INHERITS_FROM",)),
}


class Store:
    def __init__(self, driver: Driver, authorized: Repository):
        if not authorized.identity:
            raise ValueError("missing repository grant")
        self.driver = driver
        self.key = scope(authorized)

    def save(self, graph: Graph) -> None:
        key = self.key
        if scope(graph.repo) != key:
            raise PermissionError("snapshot outside grant")
        nodes = [
            dict(
                asdict(n),
                uid=n.uid(key),
                scope=key,
                repository=graph.repo.identity,
                commit=graph.repo.commit,
            )
            for n in graph.nodes
        ]
        ids = {row["uid"] for row in nodes}
        if len(ids) != len(nodes) or any(
            e.kind not in RELATIONS
            or e.source.uid(key) not in ids
            or e.target.uid(key) not in ids
            for e in graph.edges
        ):
            raise ValueError("invalid graph")
        with self.driver.session(database="neo4j") as session:
            with session.begin_transaction(timeout=30) as tx:
                tx.run(
                    "CREATE CONSTRAINT atlas_uid IF NOT EXISTS FOR (n:Atlas) REQUIRE n.uid IS UNIQUE"
                ).consume()
                tx.run(
                    "CREATE INDEX atlas_scope IF NOT EXISTS FOR (n:Atlas) ON (n.scope)"
                ).consume()
                tx.commit()
            with session.begin_transaction(timeout=120) as tx:
                # Replace only this snapshot atomically. Foreign edges cause a rollback.
                tx.run(
                    "MATCH (:Atlas {scope:$s})-[r {scope:$s}]->(:Atlas {scope:$s}) DELETE r",
                    s=key,
                ).consume()
                tx.run("MATCH (n:Atlas {scope:$s}) DELETE n", s=key).consume()
                for group in batched(nodes, 500):
                    tx.run(
                        "UNWIND $rows AS row CREATE (n:Atlas) SET n = row",
                        rows=list(group),
                    ).consume()
                for kind in RELATIONS:
                    rows = [
                        dict(
                            a=e.source.uid(key),
                            b=e.target.uid(key),
                            inferred=e.inferred,
                        )
                        for e in graph.edges
                        if e.kind == kind
                    ]
                    for batch in batched(rows, 500):
                        tx.run(
                            "UNWIND $rows AS row MATCH (a:Atlas {scope:$s,uid:row.a}), (b:Atlas {scope:$s,uid:row.b}) "
                            f"CREATE (a)-[:{kind} {{scope:$s,inferred:row.inferred}}]->(b)",
                            s=key,
                            rows=list(batch),
                        ).consume()
                tx.commit()

    def query(
        self,
        mode: str,
        target: str,
        depth: int = 1,
        limit: int = 25,
        confirmed: bool = False,
    ) -> list[dict[str, Any]]:
        if (
            not target.strip()
            or len(target) > 2048
            or not 1 <= depth <= 4
            or not 1 <= limit <= 100
        ):
            raise ValueError("expected target, depth 1..4 and limit 1..100")
        if mode != "lookup" and mode not in MODES:
            raise ValueError("unknown graph operation")
        with self.driver.session(
            database="neo4j", default_access_mode="READ"
        ) as session:
            with session.begin_transaction(timeout=5) as tx:
                roots = tx.run(
                    """MATCH (n:Atlas {scope:$s})
                    WHERE n.uid=$target OR n.name=$target OR (n.kind='File' AND n.path=$target)
                    RETURN properties(n) AS node ORDER BY n.path,n.offset,n.uid LIMIT $limit""",
                    s=self.key,
                    target=target,
                    limit=limit,
                ).data()
                if mode == "lookup":
                    return roots
                return self._walk(
                    tx, [r["node"]["uid"] for r in roots], mode, depth, limit, confirmed
                )

    def _walk(
        self,
        tx: Transaction,
        front: list[str],
        mode: str,
        depth: int,
        limit: int,
        confirmed: bool,
    ) -> list[dict[str, Any]]:
        reverse, kinds = MODES[mode]
        arrow = "<-[r]-" if reverse else "-[r]->"
        statement = f"""UNWIND $front AS id
            MATCH (a:Atlas {{scope:$s,uid:id}}){arrow}(b:Atlas {{scope:$s}})
            WHERE r.scope=$s AND type(r) IN $kinds AND (NOT $confirmed OR r.inferred=false)
            RETURN a.uid AS via,properties(b) AS node,type(r) AS relationship,r.inferred AS inferred
            ORDER BY via,relationship,b.uid LIMIT $remaining"""
        seen = set(front)
        out: list[dict[str, Any]] = []
        for hop in range(1, depth + 1):
            if not front or len(out) >= limit:
                break
            rows = tx.run(
                statement,
                s=self.key,
                front=front,
                kinds=list(kinds),
                confirmed=confirmed,
                remaining=limit - len(out),
            )
            front = []
            for row in rows:
                out.append(dict(row.data(), depth=hop))
                uid = row["node"]["uid"]
                if uid not in seen:
                    seen.add(uid)
                    front.append(uid)
        return out
