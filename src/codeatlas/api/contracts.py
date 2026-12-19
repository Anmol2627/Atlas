"""Version 1 public contracts. Unknown input fields are errors."""

from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from codeatlas.retrieval.context import Evidence

Alias = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,64}$")]
Text = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1024)
]
Sha = Annotated[str, StringConstraints(pattern=r"^(?:[0-9a-f]{40}|[0-9a-f]{64})$")]
Limit = Annotated[int, Field(ge=1, le=20)]
Offset = Annotated[int, Field(ge=0, le=99)]
Depth = Annotated[int, Field(ge=1, le=4)]
Line = Annotated[int, Field(ge=1, le=1000000)]
Mode = Literal[
    "lookup",
    "references",
    "callers",
    "callees",
    "impact",
    "tests",
    "members",
    "dependencies",
    "bases",
]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Snapshot(Contract):
    commit: Sha | None = None


class Search(Snapshot):
    mode: Literal["dense", "sparse", "hybrid", "graph", "exact"] = "hybrid"
    language: Literal["python", "javascript", "typescript", "tsx"] | None = None
    query: Text
    limit: Limit = 5
    offset: Offset = 0
    path: Text | None = None


class Question(Snapshot):
    query: Text
    budget: int = Field(default=1024, ge=1, le=4096)
    generate: bool = False


class GraphQuery(Snapshot):
    mode: Mode
    target: Text
    depth: Depth = 1
    limit: Limit = 10
    offset: Offset = 0


class FileQuery(Snapshot):
    path: Text
    start: Line
    end: Line

    @model_validator(mode="after")
    def range_ok(self) -> Self:
        if not 0 <= self.end - self.start < 100:
            raise ValueError("expected one to 100 lines")
        return self


class Item(Contract):
    path: str
    start: int
    end: int
    text: str | None = None
    score: float | None = None
    symbol: str | None = None
    kind: str | None = None
    uid: str | None = None
    via: str | None = None
    relationship: str | None = None
    inferred: bool | None = None
    depth: int | None = None


class Version(Contract):
    version: Literal["v1"] = "v1"


class Result(Version):
    repository: str
    commit: Sha
    items: list[Item]
    next_offset: int | None = None
    evidence: Evidence | None = None
    answer: str | None = None
    sufficient: bool | None = None


class Status(Version):
    repository: str
    status: str
    commit: Sha | None = None
    job_id: str | None = None
    stage: str | None = None


class Health(Version):
    status: str


class Error(Version):
    error: str


class Failure(Exception):
    def __init__(self, status: int, code: str):
        self.status = status
        self.code = code
        super().__init__(code)
