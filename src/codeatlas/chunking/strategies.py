"""Phase 3. All offsets are anchored to the original UTF-8 source."""

from bisect import bisect_left
from typing import Any, Protocol

from langchain_core.documents import Document
from langchain_text_splitters import Language, RecursiveCharacterTextSplitter

from codeatlas.ingestion.models import CodeSymbol
from codeatlas.ingestion.parser import parse

from . import SourceSplitter


class Chunker(Protocol):
    def split(self, doc: Document) -> list[Document]: ...


class CodeChunker:
    def __init__(
        self, strategy: str, tokenizer: Any, size: int = 192, overlap: int = 32
    ) -> None:
        if (
            strategy not in {"fixed", "recursive", "ast"}
            or not 0 <= overlap < size <= 254
        ):
            raise ValueError("invalid strategy or token budget")
        self.strategy = strategy
        self.fixed = SourceSplitter(tokenizer, size, overlap)
        self.size = size
        self.stride = size - overlap
        self.tokenizer = tokenizer

    def split(
        self, doc: Document, parsed: list[CodeSymbol] | None = None
    ) -> list[Document]:
        src = doc.page_content
        raw = src.encode()
        newlines = [i for i, c in enumerate(raw) if c == 10]
        lang = doc.metadata.get("language")
        symbols: list[CodeSymbol] = parsed or []
        if parsed is None and lang in ("python", "javascript", "typescript", "tsx"):
            try:
                symbols, _ = parse(raw, lang)
            except (KeyError, ValueError, RuntimeError):
                pass
        symbols = [s for s in symbols if s.kind != "import"]
        bounds = {0, len(raw)}
        if self.strategy == "ast":
            for s in symbols:
                bounds.update((s.start_byte, s.end_byte))
        cuts = sorted(bounds)
        output = []
        for start, end in zip(cuts[:-1], cuts[1:], strict=True):
            piece = raw[start:end].decode()
            if not piece.strip():
                continue
            for off, child in self.parts(piece, lang):
                a = start + len(piece[:off].encode())
                b = a + len(child.encode())
                owners = [s for s in symbols if s.start_byte <= a and b <= s.end_byte]
                owner = owners[-1] if owners else None
                parent = owner if self.strategy == "ast" else None
                meta = {
                    **doc.metadata,
                    "strategy": self.strategy,
                    "start": 1 + bisect_left(newlines, a),
                    "end": 1 + bisect_left(newlines, b - 1),
                    "start_byte": a,
                    "end_byte": b,
                    "symbol": ".".join(s.name for s in owners) or None,
                    "symbols": [
                        s.name for s in symbols if s.start_byte < b and a < s.end_byte
                    ],
                }
                if parent:
                    meta.update(
                        parent_start=parent.start_line,
                        parent_end=parent.end_line,
                        parent_start_byte=parent.start_byte,
                        parent_end_byte=parent.end_byte,
                    )
                output.append(Document(page_content=child, metadata=meta))
        # Attach an exact lookup key only to the child containing the declaration.
        for symbol in symbols:
            pos = raw.find(symbol.name.encode(), symbol.start_byte, symbol.end_byte)
            if pos < 0:
                continue
            scope = [
                s.name
                for s in symbols
                if s.start_byte <= symbol.start_byte and symbol.end_byte <= s.end_byte
            ]
            for chunk in output:
                m = chunk.metadata
                if m["start_byte"] <= pos < m["end_byte"]:
                    m.setdefault("definitions", []).extend(
                        dict.fromkeys([symbol.name, ".".join(scope)])
                    )
                    break
        return output

    def parts(self, text: str, lang: str | None) -> list[tuple[int, str]]:
        def length(t: str) -> int:
            return len(
                self.tokenizer(t, add_special_tokens=False, verbose=False)["input_ids"]
            )

        pieces = [text]
        if self.strategy == "recursive" or (
            self.strategy == "ast" and length(text) > self.size
        ):
            language = {
                "python": Language.PYTHON,
                "javascript": Language.JS,
                "typescript": Language.TS,
                "tsx": Language.TS,
            }.get(lang or "")
            opts: dict[str, Any] = dict(
                chunk_size=self.size,
                chunk_overlap=0,
                length_function=length,
                strip_whitespace=False,
            )
            splitter = (
                RecursiveCharacterTextSplitter.from_language(language, **opts)
                if language
                else RecursiveCharacterTextSplitter(**opts)
            )
            pieces = splitter.split_text(text)
        result = []
        cursor = 0
        for p in pieces:
            at = text.index(p, cursor)
            cursor = at + len(p)
            if not p.strip():
                continue
            if self.strategy == "fixed" or length(p) > self.size:
                offsets = self.tokenizer(
                    p,
                    add_special_tokens=False,
                    return_offsets_mapping=True,
                    verbose=False,
                )["offset_mapping"]
                for i, c in enumerate(self.fixed.chunks("", p)):
                    result.append((at + offsets[i * self.stride][0], c.text))
            else:
                result.append((at, p))
        return result


def expand(child: Document, source: Document) -> Document:
    m = child.metadata
    if "parent_start_byte" not in m:
        return child
    if any(
        m.get(k) != source.metadata.get(k)
        for k in ("path", "commit", "repository", "sha256")
    ):
        raise ValueError("parent source mismatch")
    a, b = m["parent_start_byte"], m["parent_end_byte"]
    return Document(
        page_content=source.page_content.encode()[a:b].decode(),
        metadata={
            **m,
            "start": m["parent_start"],
            "end": m["parent_end"],
            "start_byte": a,
            "end_byte": b,
        },
    )
