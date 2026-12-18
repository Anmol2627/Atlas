"""Read small UTF-8 sources from a stable local directory."""

from collections.abc import Iterator
from pathlib import Path

from langchain_core.document_loaders import BaseLoader
from langchain_core.documents import Document

SKIP = {"node_modules", "dist", "build", "venv", "vendor", "__pycache__"}
LIMIT = 512_000


def sources(root: Path) -> Iterator[tuple[str, str]]:
    if not root.is_dir() or root.is_symlink() or root.is_junction():
        raise ValueError("Expected a local directory without links")
    root = root.resolve()
    for folder, dirs, files in root.walk():
        dirs[:] = sorted(
            d
            for d in dirs
            if d not in SKIP
            and not d.startswith(".")
            and not (folder / d).is_junction()
            and not (folder / d).is_symlink()
        )
        for name in sorted(files):
            path = folder / name
            if name.startswith(".") or path.suffix not in {
                ".py",
                ".js",
                ".jsx",
                ".ts",
                ".tsx",
            }:
                continue
            try:
                if (
                    path.is_symlink()
                    or not path.is_file()
                    or not path.resolve().is_relative_to(root)
                ):
                    continue
                with path.open("rb") as stream:
                    raw = stream.read(LIMIT + 1)
                if len(raw) > LIMIT or b"\x00" in raw:
                    continue
                yield (
                    path.relative_to(root).as_posix(),
                    raw.decode("utf-8-sig").replace("\r\n", "\n"),
                )
            except (OSError, UnicodeError):
                continue


class SourceLoader(BaseLoader):
    def __init__(self, root: Path) -> None:
        self.root = root

    def lazy_load(self) -> Iterator[Document]:
        for path, text in sources(self.root):
            yield Document(page_content=text, metadata={"path": path})
