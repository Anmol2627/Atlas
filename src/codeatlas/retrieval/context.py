"""Assemble verbatim, non-overlapping source ranges within an evidence budget."""

from collections.abc import Sequence
from typing import Protocol

from langchain_core.documents import Document
from pydantic import BaseModel


class Tokenizer(Protocol):
    def encode_ordinary(self, text: str) -> list[int]: ...


class Citation(BaseModel):
    repository: str
    commit: str
    path: str
    start: int
    end: int
    start_byte: int
    end_byte: int
    rank: int

    @property
    def label(self) -> str:
        return f"[{self.repository}@{self.commit} {self.path}:{self.start}-{self.end}]"


class Evidence(BaseModel):
    text: str
    tokens: int
    citations: list[Citation]


def spans(doc: Document) -> list[tuple[int, int, bytes]]:
    m = doc.metadata
    child = doc.page_content.encode()
    a = m["start_byte"]
    result = [(a, m["start"], child)]
    if m.get("context"):
        parent = m["context"].encode()
        start = m["parent_start_byte"]
        offset = a - start
        if (
            offset >= 0
            and start + len(parent) == m["parent_end_byte"]
            and parent[offset : offset + len(child)] == child
        ):
            result.insert(0, (start, m["parent_start"], parent))
    return result


def assemble(
    documents: Sequence[Document], budget: int, tokenizer: Tokenizer
) -> Evidence:
    if budget < 0:
        raise ValueError("negative evidence budget")
    selected = Evidence(text="", tokens=0, citations=[])
    covered: dict[tuple[str, str, str], list[tuple[int, int]]] = {}
    for rank, doc in enumerate(documents, 1):
        m = doc.metadata
        key = (m["repository"], m["commit"], m["path"])
        intervals = covered.setdefault(key, [])
        for offset, line, raw in spans(doc):
            # Subtract earlier selections in byte space. Keep both sides of an overlap.
            cursor = offset
            stop = offset + len(raw)
            segments = []
            for lo, hi in sorted(intervals) + [(stop, stop)]:
                if hi <= cursor:
                    continue
                if lo > cursor:
                    segments.append((cursor, min(lo, stop)))
                cursor = max(cursor, hi)
                if cursor >= stop:
                    break
            blocks = []
            citations = []
            for a, b in segments:
                fragment = raw[a - offset : b - offset]
                if not fragment.strip():
                    continue
                first = line + raw[: a - offset].count(b"\n")
                citation = Citation(
                    repository=key[0],
                    commit=key[1],
                    path=key[2],
                    start=first,
                    end=first + fragment[:-1].count(b"\n"),
                    start_byte=a,
                    end_byte=b,
                    rank=rank,
                )
                blocks.append(citation.label + "\n" + fragment.decode())
                citations.append(citation)
            if not blocks:
                break
            trial = "\n\n".join(([selected.text] if selected.text else []) + blocks)
            count = len(tokenizer.encode_ordinary(trial))
            if count <= budget:
                selected = Evidence(
                    text=trial, tokens=count, citations=selected.citations + citations
                )
                intervals.extend((c.start_byte, c.end_byte) for c in citations)
                break
    return selected
