"""Offline, fixed-protocol symbol answers. Local Ollama only, no pulls."""

import json
import os
import re
from collections.abc import Iterator
from pathlib import Path
from time import perf_counter

import httpx
import tiktoken
from sources import DATA, PINS, sources

from atlas.generation.grounded import ABSTAIN, LangChainChat, fragments, grounded
from atlas.retrieval.context import Citation, Evidence

MODEL = "llama3.2:1b"
BASE = "http://127.0.0.1:11434"
TASK = "Identify the single function or class that implements this. In the JSON claim field give only its exact Python name. Quote its declaration from the source. Return one JSON object with claim, source and quote. "
OUT = Path(os.getenv("ATLAS_RESULTS", "data/repeat"))


class Local:
    def __init__(self) -> None:
        self.raw = ""

    def stream(self, system: str, question: str, evidence: str) -> Iterator[str]:
        for delta in LangChainChat().stream(system, question, evidence):
            self.raw += delta
            yield delta


def reconstruct(slug, sha, files, arm):
    blocks = []
    citations = []
    for path, start, end, a, b, valid in arm["citations"]:
        raw = files[path].encode()
        if (
            not valid
            or start != 1 + raw[:a].count(b"\n")
            or end != 1 + raw[: b - 1].count(b"\n")
        ):
            raise ValueError("citation mismatch")
        cite = Citation(
            repository="benchmark:v1:" + slug,
            commit=sha,
            path=path,
            start=start,
            end=end,
            start_byte=a,
            end_byte=b,
            rank=len(citations) + 1,
        )
        blocks.append(cite.label + "\n" + raw[a:b].decode())
        citations.append(cite)
    text = "\n\n".join(blocks)
    if len(tiktoken.get_encoding("cl100k_base").encode_ordinary(text)) != arm["tokens"]:
        raise ValueError("token mismatch")
    return Evidence(text=text, citations=citations, tokens=arm["tokens"])


def score(evidence: Evidence, answer: str, expected: str):
    if answer == ABSTAIN:
        return dict(prediction=None, correct=False, supported=False, cited=False)
    for i, (c, block) in enumerate(fragments(evidence), 1):
        if answer.endswith(" " + c.label):
            name = answer.removesuffix(" " + c.label)
            is_name = bool(re.fullmatch(r"[A-Za-z_]\w*", name))
            declared = is_name and bool(
                re.search(
                    r"(?m)^\s*(?:async\s+)?(?:class|def)\s+" + re.escape(name) + r"\b",
                    block,
                )
            )
            return dict(
                prediction=name if is_name else "<format mismatch>",
                correct=name == expected,
                supported=declared,
                cited=True,
                source=i,
            )
    raise ValueError("unmatched response")


def main():
    os.environ.update(
        LLM_MODEL=MODEL,
        LLM_STREAMING="false",
        LLM_URL=BASE + "/v1/chat/completions",
        LLM_API_KEY="",
        LANGCHAIN_TRACING_V2="false",
        LANGSMITH_TRACING="false",
        LANGCHAIN_TRACING="false",
    )
    with httpx.Client(trust_env=False, base_url=BASE) as client:
        tags = client.get("/api/tags").raise_for_status().json()["models"]
        meta = next((m for m in tags if m["name"] == MODEL), None)
        if not meta:
            raise ValueError("local model missing")
        version = client.get("/api/version").raise_for_status().json()["version"]
    rows = []
    pins = json.loads(PINS.read_bytes())
    for q in map(json.loads, (DATA / "questions.jsonl").read_bytes().splitlines()):
        if q["kind"] != "semantic":
            continue
        slug = q["repo"]
        pin, files = sources(slug, pins[slug])
        run = json.loads((OUT / (slug.replace("/", "-") + ".json")).read_bytes())
        if run["source"] != pin:
            raise ValueError(slug)
        arm = next(r for r in run["rows"] if r["id"] == q["id"])["arms"]["adaptive"]
        evidence = reconstruct(slug, pin["commit"], files, arm)
        model = Local()
        start = perf_counter()
        answer = next(grounded(model, TASK + q["query"], evidence))
        elapsed = 1000 * (perf_counter() - start)
        expected = q["anchor"].split()[-1]
        result = score(evidence, answer, expected)
        result.update(
            id=q["id"],
            expected=expected,
            elapsed_ms=elapsed,
            available=any(
                q["anchor"] in text and c.path in q["gold"]
                for c, text in fragments(evidence)
            ),
            explicit_abstention=model.raw.strip() == "ABSTAIN",
        )
        rows.append(result)
        print(q["id"], result["prediction"], flush=True)
    output = dict(
        model=MODEL,
        digest=meta["digest"],
        version=version,
        arm="adaptive",
        temperature=0,
        rows=rows,
    )
    (OUT / "answers.json").write_text(
        json.dumps(output, indent=2) + "\n", encoding="utf8", newline="\n"
    )


if __name__ == "__main__":
    main()
