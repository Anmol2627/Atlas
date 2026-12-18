from bisect import bisect_right
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from typing import Any

from langchain_core.documents import Document
from langchain_text_splitters import TextSplitter


@dataclass(frozen=True)
class Chunk:
    path: str
    start: int
    end: int
    text: str


def windows(
    path: str, text: str, offsets: list[tuple[int, int]], size: int, overlap: int
) -> Iterator[Chunk]:
    if not 0 <= overlap < size <= 254:
        raise ValueError("Require 0 <= overlap < size <= 254")
    newlines = [i for i, c in enumerate(text) if c == "\n"]
    for i in range(0, len(offsets), size - overlap):
        stop = min(i + size, len(offsets))
        left, right = offsets[i][0], offsets[stop - 1][1]
        yield Chunk(
            path,
            1 + bisect_right(newlines, left),
            1 + bisect_right(newlines, right - 1),
            text[left:right],
        )
        if stop == len(offsets):
            break


class SourceSplitter(TextSplitter):
    """Use MiniLM offsets so repeated lines keep their own source locations."""

    def __init__(self, tokenizer: Any, size: int, overlap: int) -> None:
        super().__init__(chunk_size=size, chunk_overlap=overlap)
        self.tokenizer = tokenizer

    def chunks(self, path: str, text: str) -> Iterator[Chunk]:
        tokens = self.tokenizer(
            text,
            add_special_tokens=False,
            return_offsets_mapping=True,
            truncation=False,
            verbose=False,
        )
        return windows(
            path, text, tokens["offset_mapping"], self._chunk_size, self._chunk_overlap
        )

    def split_text(self, text: str) -> list[str]:
        return [c.text for c in self.chunks("", text)]

    def iter_documents(self, documents: Iterable[Document]) -> Iterator[Document]:
        for doc in documents:
            for chunk in self.chunks(doc.metadata["path"], doc.page_content):
                yield Document(
                    page_content=chunk.text,
                    metadata={**doc.metadata, "start": chunk.start, "end": chunk.end},
                )

    def split_documents(self, documents: Iterable[Document]) -> list[Document]:
        return list(self.iter_documents(documents))
