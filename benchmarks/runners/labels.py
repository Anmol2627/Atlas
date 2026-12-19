"""Closed-world known-item tasks. Never import a target package."""

import ast
import json
import random
from collections import Counter, defaultdict
from pathlib import Path

from sources import CFG, DATA, PINS, encode, sources


def tasks(files):
    defs = defaultdict(list)
    uses = defaultdict(dict)
    tests = defaultdict(dict)
    imports = defaultdict(dict)
    modules = {
        p.removeprefix("src/")
        .removesuffix(".py")
        .removesuffix("/__init__")
        .replace("/", "."): p
        for p in files
    }
    for p, text in sorted(files.items()):
        try:
            tree = ast.parse(text)
        except SyntaxError as err:
            raise ValueError(p) from err
        test = Path(p).name.startswith("test_") or Path(p).name.endswith("_test.py")
        if not test and "tests" not in p.split("/"):
            for n in tree.body:
                if (
                    isinstance(n, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
                    and len(n.name) >= 5
                    and not n.name.startswith("_")
                ):
                    defs[n.name].append((p, n.lineno))
        module = p.removeprefix("src/").split("/")[:-1]
        for node in ast.walk(tree):
            if test and isinstance(node, (ast.Name, ast.Attribute)):
                name = node.id if isinstance(node, ast.Name) else node.attr
                tests[name].setdefault(p, node.lineno)
            if not isinstance(node, ast.ImportFrom) or not node.module:
                continue
            parts = module[: len(module) + 1 - node.level] if node.level else []
            dest = modules.get(".".join([*parts, node.module]))
            if not dest or dest == p:
                continue
            imports[p].setdefault(dest, node.lineno)
            for alias in node.names:
                uses[dest, alias.name].setdefault(p, node.lineno)
    for name, locations in sorted(defs.items()):
        if len(locations) != 1:
            continue
        p, line = locations[0]
        yield "symbol", name, {p: line}
        if uses[p, name]:
            yield (
                "cross_file",
                f"Where is {name} defined and which files import it directly from its defining module?",
                {p: line, **uses[p, name]},
            )
        if tests[name]:
            yield (
                "tests",
                f"Which test files reference {name} as a name or attribute?",
                tests[name],
            )
    for p, matches in sorted(imports.items()):
        yield (
            "dependencies",
            f"Which local modules does `{p}` import using from statements?",
            {d: 1 for d in matches},
        )


def main():
    pins = json.loads(PINS.read_bytes())
    rows = []
    for slug in CFG["test"]:
        _, files = sources(slug, pins[slug])
        pools = defaultdict(list)
        for kind, q, locations in tasks(files):
            pools[kind].append((q, locations))
        for kind, pool in sorted(pools.items()):
            rng = random.Random(f"{CFG['seed']}/{slug}/{kind}")
            for q, loc in rng.sample(pool, min(CFG["per_category"], len(pool))):
                rows.append(dict(repo=slug, kind=kind, query=q, gold=sorted(loc)))
        for line in (DATA / "semantic.txt").read_text(encoding="utf8").splitlines():
            repo, path, anchor, q = line.split("|")
            if slug == repo:
                if anchor not in files[path]:
                    raise ValueError(line)
                rows.append(
                    dict(
                        repo=slug, kind="semantic", query=q, gold=[path], anchor=anchor
                    )
                )
    if len({(x["repo"], x["query"]) for x in rows}) != len(rows):
        raise ValueError("duplicate")
    print(len(rows), Counter(x["kind"] for x in rows))
    target = DATA / "questions.jsonl"
    result = b"".join(encode(dict(id=i, **r)) for i, r in enumerate(rows, 1))
    if target.exists() and target.read_bytes() != result:
        raise ValueError("frozen dataset differs")
    target.write_bytes(result)


if __name__ == "__main__":
    main()
