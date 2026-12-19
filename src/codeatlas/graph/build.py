"""Construct a deterministic graph without importing repository code."""

import hashlib
import json
import posixpath as paths
import re
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import PurePosixPath

from pydantic import BaseModel
from tree_sitter import Node, Parser

from codeatlas.ingestion.models import CodeSymbol, LanguageName, Report, Repository
from codeatlas.ingestion.parser import grammar, parse, text
from codeatlas.ingestion.pipeline import SnapshotLoader
from codeatlas.ingestion.snapshot import Entries


def digest(*parts: object) -> str:
    return hashlib.sha256(json.dumps(parts, separators=(",", ":")).encode()).hexdigest()


def scope(repo: Repository) -> str:
    return digest(repo.identity, repo.commit)


@dataclass(frozen=True, order=True)
class Vertex:
    kind: str
    path: str
    name: str
    line: int = 0
    end: int = 0
    offset: int = 0
    language: str = ""

    def uid(self, key: str) -> str:
        return digest(key, self.path, self.kind, self.name, self.offset)


@dataclass(frozen=True, order=True)
class Link:
    source: Vertex
    kind: str
    target: Vertex
    inferred: bool = False


@dataclass
class Graph:
    repo: Repository
    nodes: list[Vertex]
    edges: list[Link]
    errors: list[str]


def walk(root: Node) -> Iterator[Node]:
    todo = [root]
    while todo:
        node = todo.pop()
        yield node
        todo.extend(reversed(node.named_children))


def field(node: Node, name: str) -> str:
    value = node.child_by_field_name(name)
    return text(value) if value else ""


def module(
    path: str, spec: str, python: bool, files: dict[str, Vertex]
) -> Vertex | None:
    if not spec:
        return None
    if python:
        dots = len(spec) - len(spec.lstrip("."))
        prefix = paths.join(paths.dirname(path), "../" * (dots - 1)) if dots else ""
        stem = paths.normpath(paths.join(prefix, spec[dots:].replace(".", "/")))
        options = [stem + ".py", paths.normpath(stem + "/__init__.py")]
        if not dots:
            options += ["src/" + x for x in options]
    else:
        if not spec.startswith(("./", "../")):
            return None
        stem = paths.normpath(paths.join(paths.dirname(path), spec))
        options = (
            [stem]
            if paths.splitext(stem)[1]
            else [stem + ext for ext in (".ts", ".tsx", ".js", ".jsx", ".mjs")]
        )
    matches = [
        files[x]
        for x in options
        if x in files and (files[x].language == "python") == python
    ]
    return matches[0] if len(matches) == 1 else None


def imports(node: Node, python: bool) -> Iterator[tuple[str, str, str]]:
    """Yield module, exported name (empty for module imports), local binding."""
    if python:
        spec = field(node, "module_name")
        for part in node.children_by_field_name("name"):
            name = field(part, "name") or text(part)
            yield spec or name, name if spec else "", field(part, "alias") or name
    else:
        source = field(node, "source")[1:-1]
        yield source, "", ""
        for sub in walk(node):
            if sub.type == "import_specifier":
                name = field(sub, "name")
                yield source, name, field(sub, "alias") or name


def is_test(path: str) -> bool:
    return bool(
        re.search(r"(^|/)(tests?/|__tests__/|test_)|(_test|\.test|\.spec)\.", path)
    )


class Facts(BaseModel):
    symbols: list[CodeSymbol]
    broken: bool
    imports: list[tuple[str, str, str]] = []
    uses: list[tuple[int, str, str]] = []


def extract(raw: bytes, lang: LanguageName) -> Facts:
    symbols, broken = parse(raw, lang)
    facts = Facts(symbols=symbols, broken=broken)
    if broken:
        return facts
    python = lang == "python"
    tree = Parser(grammar(lang)[0]).parse(raw).root_node
    for statement in tree.named_children:
        if statement.type in ("import_statement", "import_from_statement"):
            facts.imports.extend(imports(statement, python))
    offsets = {s.start_byte for s in symbols if s.kind != "import"}
    # Carry lexical ownership down the AST, including nested declarations.
    todo = [(tree, -1, frozenset[str]())]
    while todo:
        n, owner, shadowed = todo.pop()
        if n.type in {
            "class_definition",
            "class_declaration",
            "function_definition",
            "function_declaration",
            "generator_function_declaration",
            "variable_declarator",
            "method_definition",
        }:
            owner = n.start_byte if n.start_byte in offsets else owner
        params = n.child_by_field_name("parameters")
        if params:
            shadowed = shadowed.union(
                text(c) for c in walk(params) if c.type == "identifier"
            )
        todo.extend((child, owner, shadowed) for child in n.named_children)
        relation = ""
        targets: list[str] = []
        if n.type in ("call", "call_expression", "new_expression"):
            relation = "CALLS"
            targets = [field(n, "function") or field(n, "constructor")]
        elif n.type == "class_definition":
            bases = n.child_by_field_name("superclasses")
            relation = "INHERITS_FROM"
            targets = [text(b) for b in bases.named_children] if bases else []
        elif n.type == "class_heritage":
            relation = "INHERITS_FROM"
            targets = [
                field(c, "value") or text(c)
                for c in n.named_children
                if c.type in ("extends_clause", "identifier", "member_expression")
            ]
        elif (
            n.type == "identifier"
            and n.parent
            and n.parent.type
            in (
                "return_statement",
                "arguments",
                "argument_list",
                "assignment",
                "variable_declarator",
            )
        ):
            if n.parent.parent and n.parent.parent.type == "class_definition":
                continue
            if n.parent.type in (
                "assignment",
                "variable_declarator",
            ) and n != n.parent.child_by_field_name("right" if python else "value"):
                continue
            relation = "REFERENCES"
            targets = [text(n)]
        for expr in targets:
            if expr.partition(".")[0] in shadowed:
                continue
            facts.uses.append((owner, relation, expr))
    return facts


def build(
    repo: Repository, entries: Entries, cached: dict[str, Facts] | None = None
) -> Graph:
    root = Vertex("Repository", "", repo.identity)
    files: dict[str, Vertex] = {}
    edges: set[Link] = set()
    nodes = [root]
    errors = []
    declarations: dict[tuple[str, int], Vertex] = {}
    names: dict[tuple[str, str], set[Vertex]] = defaultdict(set)
    sources: dict[str, tuple[Facts, LanguageName]] = {}
    for doc in SnapshotLoader(entries, Report(repository=repo)).lazy_load():
        path = doc.metadata["path"]
        language: LanguageName = doc.metadata["language"]
        raw = doc.page_content.encode()
        file = Vertex("File", path, paths.basename(path), language=language)
        files[path] = file
        nodes.append(file)
        edges.add(Link(root, "CONTAINS", file))
        facts = cached[path] if cached is not None else extract(raw, language)
        symbols = facts.symbols
        if facts.broken:
            errors.append(path)
            continue
        sources[path] = (facts, language)
        stack: list[tuple[int, Vertex]] = []
        for s in symbols:
            if s.kind == "import":
                continue
            while stack and stack[-1][0] <= s.start_byte:
                stack.pop()
            item = Vertex(
                s.kind.title(),
                path,
                s.name,
                s.start_line,
                s.end_line,
                s.start_byte,
                language,
            )
            nodes.append(item)
            declarations[path, s.start_byte] = item
            owner = stack[-1][1] if stack else file
            edges.add(Link(owner, "DEFINES", item))
            if not stack:
                names[path, s.name].add(item)
            stack.append((s.end_byte, item))
    for path, (facts, lang) in sources.items():
        file = files[path]
        python = lang == "python"
        bindings: dict[str, set[Vertex]] = defaultdict(set)
        for spec, export, alias in facts.imports:
            dest = module(path, spec, python, files)
            if dest is None:
                continue
            inferred = (
                python and not spec.startswith(".") and dest.path.startswith("src/")
            ) or (not python and not paths.splitext(spec)[1])
            edges.add(Link(file, "IMPORTS", dest, inferred))
            if alias:
                bindings[alias].update(names[dest.path, export] if export else {dest})
            if is_test(path) and not is_test(dest.path):
                edges.add(Link(file, "TESTS", dest, True))

        def resolve(
            expr: str, path: str = path, bindings: dict[str, set[Vertex]] = bindings
        ) -> Vertex | None:
            prefix, _, tail = expr.rpartition(".")
            if prefix:
                choices = bindings.get(prefix, set())
                if len(choices) != 1:
                    return None
                parent = next(iter(choices))
                if parent.kind != "File":
                    return None
                matches = names[parent.path, tail]
            else:
                matches = names[path, tail] | bindings.get(tail, set())
            return next(iter(matches)) if len(matches) == 1 else None

        for offset, relation, expr in facts.uses:
            owner = declarations.get((path, offset), file)
            target = resolve(expr)
            if (
                not target
                or target.kind == "File"
                or (relation == "INHERITS_FROM" and target.kind != "Class")
            ):
                continue
            edges.add(Link(owner, relation, target, True))
            if relation == "CALLS" and is_test(path) and not is_test(target.path):
                edges.add(Link(owner, "TESTS", target, True))
        if is_test(path):
            stem = re.sub(
                r"^test_|(_test|\.test|\.spec)$", "", PurePosixPath(path).stem
            )
            candidates = [
                f
                for f in files.values()
                if not is_test(f.path)
                and PurePosixPath(f.path).stem == stem
                and file.language == f.language
            ]
            if len(candidates) == 1:
                edges.add(Link(file, "TESTS", candidates[0], True))
    return Graph(repo, sorted(nodes), sorted(edges), errors)
