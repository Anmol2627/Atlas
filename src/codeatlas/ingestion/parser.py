"""Static declarations only. Never import the analyzed program."""

from functools import cache

import tree_sitter_javascript as js
import tree_sitter_python as py
import tree_sitter_typescript as ts
from tree_sitter import Language, Node, Parser, Query, QueryCursor

from .models import CodeSymbol, LanguageName


@cache
def grammar(name: LanguageName) -> tuple[Language, Query]:
    provider = {
        "python": py.language,
        "javascript": js.language,
        "typescript": ts.language_typescript,
        "tsx": ts.language_tsx,
    }[name]
    lang = Language(provider())
    patterns = (
        """
    (function_definition) @function
    (class_definition) @class
    (import_statement) @import
    (import_from_statement) @import
    """
        if name == "python"
        else """
    (class_declaration) @class
    (function_declaration) @function
    (generator_function_declaration) @function
    (method_definition) @method
    (import_statement) @import
    (variable_declarator value: [(arrow_function) (function_expression)]) @function
    """
    )
    return lang, Query(lang, patterns)


def text(n: Node) -> str:
    return (n.text or b"").decode("utf8")


def documentation(n: Node, body: Node | None, python: bool) -> str | None:
    if python:
        if body:
            first = next((c for c in body.named_children if c.type != "comment"), None)
            if first and first.type == "expression_statement" and first.named_children:
                value = first.named_children[0]
                if value.type == "string" and not any(
                    c.type == "interpolation" for c in value.named_children
                ):
                    return "".join(
                        text(c)
                        for c in value.named_children
                        if c.type == "string_content"
                    )
        return None
    while n.parent and n.parent.type in {
        "lexical_declaration",
        "variable_declaration",
        "export_statement",
    }:
        n = n.parent
    prev = n.prev_named_sibling
    if prev and prev.type == "comment" and text(prev).startswith("/**"):
        return text(prev)[3:-2].strip()
    return None


def parse(raw: bytes, language: LanguageName) -> tuple[list[CodeSymbol], bool]:
    lang, query = grammar(language)
    root = Parser(lang).parse(raw).root_node
    result = []
    for capture, nodes in QueryCursor(query).captures(root).items():
        for node in nodes:
            if node.has_error:
                continue
            kind = capture
            if capture == "function" and language == "python":
                parent = node.parent
                while parent and parent.type in {"block", "decorated_definition"}:
                    parent = parent.parent
                if parent and parent.type == "class_definition":
                    kind = "method"
            value = (
                node.child_by_field_name("value")
                if node.type == "variable_declarator"
                else node
            )
            body = value.child_by_field_name("body") if value else None
            name = node.child_by_field_name("name")
            if kind != "import" and not name:
                continue
            stop = body.start_byte if body else node.end_byte
            result.append(
                CodeSymbol.model_validate(
                    dict(
                        kind=kind,
                        name=text(name or node),
                        signature=raw[node.start_byte : stop].decode("utf8").rstrip(),
                        docstring=documentation(node, body, language == "python"),
                        start_line=node.start_point.row + 1,
                        end_line=node.end_point.row + int(node.end_point.column > 0),
                        start_byte=node.start_byte,
                        end_byte=node.end_byte,
                    )
                )
            )
    return sorted(result, key=lambda s: s.start_byte), root.has_error
