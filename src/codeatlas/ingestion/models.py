from typing import Literal

from pydantic import BaseModel, Field

type LanguageName = Literal["python", "javascript", "typescript", "tsx"]


class Repository(BaseModel):
    identity: str
    branch: str | None
    commit: str = Field(pattern=r"^(?:[a-f0-9]{40}|[a-f0-9]{64})$")


class CodeSymbol(BaseModel):
    kind: Literal["function", "class", "method", "import"]
    name: str
    signature: str
    docstring: str | None
    start_line: int
    end_line: int
    start_byte: int
    end_byte: int


class SourceFile(BaseModel):
    path: str
    language: LanguageName
    sha256: str
    size: int
    symbols: list[CodeSymbol]


class Issue(BaseModel):
    path: str
    code: str


class Report(BaseModel):
    repository: Repository
    files: list[SourceFile] = []
    errors: list[Issue] = []
    skipped: dict[str, int] = {}
    parse_seconds: float = 0
