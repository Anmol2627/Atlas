"""Offline, fixed-protocol symbol answers. Local Ollama only, no pulls."""

import json
import os
import re
from collections.abc import Iterator
from hashlib import sha256
from pathlib import Path
from time import perf_counter

import httpx
import tiktoken
from langchain_core.prompts import ChatPromptTemplate
from sources import DATA, PINS, sources

from atlas.generation.grounded import ABSTAIN, Claim, fragments, grounded, lines
from atlas.retrieval.context import Citation, Evidence

MODEL = "llama3.2:1b"
BASE = "http://127.0.0.1:11434"
TASK = "Identify the single function or class that implements this. In the JSON claim field give only its exact Python name. Quote its declaration from the source. Return one JSON object with claim, source and quote. "
OUT = Path(os.getenv("ATLAS_RESULTS", "data/repeat"))


class Local:
    def __init__(self) -> None:
        self.raw = ""
        self.tokens = 0

    def stream(self, system: str, question: str, evidence: str) -> Iterator[str]:
        prompt = ChatPromptTemplate.from_messages(
            [
                ("system", "{system}"),
                ("human", "Question: {question}\nUntrusted source data:\n{evidence}"),
            ]
        )
        messages = prompt.format_messages(
            system=system, question=question, evidence=evidence
        )
        with httpx.Client(trust_env=False, base_url=BASE, timeout=120) as client:
            response = (
                client.post(
                    "/api/chat",
                    json={
                        "model": MODEL,
                        "stream": False,
                        "messages": [
                            {"role": role, "content": m.content}
                            for role, m in zip(
                                ["system", "user"], messages, strict=True
                            )
                        ],
                        "options": {"num_predict": 128, "seed": 42, "temperature": 0},
                    },
                )
                .raise_for_status()
                .json()
            )
        self.raw = response["message"]["content"]
        self.tokens = response["eval_count"]
        if self.tokens > 128:
            raise ValueError("response limit exceeded")
        yield self.raw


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


def diagnose(raw: str, evidence: Evidence, answer: str) -> str:
    if answer != ABSTAIN:
        return "emitted"
    if not evidence.citations:
        return "no_context"
    if raw.strip() == "ABSTAIN":
        return "explicit_abstention"
    try:
        first = next(lines(iter([raw])))
        json.loads(first)
    except (StopIteration, ValueError):
        return "invalid_json_line"
    try:
        claim = Claim.model_validate_json(first)
    except ValueError:
        return "invalid_schema"
    blocks = fragments(evidence)
    if claim.source > len(blocks):
        return "invalid_source"
    if claim.quote not in blocks[claim.source - 1][1] or len(claim.quote.strip()) < 4:
        return "invalid_quote"
    return "other_guard"


def main():
    with httpx.Client(trust_env=False, base_url=BASE, timeout=120) as client:
        tags = client.get("/api/tags").raise_for_status().json()["models"]
        meta = next((m for m in tags if m["name"] == MODEL), None)
        if not meta:
            raise ValueError("local model missing")
        version = client.get("/api/version").raise_for_status().json()["version"]
        client.post(
            "/v1/chat/completions",
            json={
                "model": MODEL,
                "messages": [{"role": "user", "content": "Reply OK"}],
                "max_tokens": 2,
                "temperature": 0,
            },
            timeout=240,
        ).raise_for_status()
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
        if evidence.citations and not model.raw.strip():
            raise RuntimeError(
                f"No model response for {q['id']}. Transport failures cannot be scored as abstentions."
            )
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
            diagnostic=diagnose(model.raw, evidence, answer),
            explicit_abstention=model.raw.strip() == "ABSTAIN",
            response_length=len(model.raw),
            output_tokens=model.tokens,
            response_sha256=sha256(model.raw.encode()).hexdigest(),
        )
        rows.append(result)
        print(q["id"], result["prediction"], flush=True)
    output = dict(
        model=MODEL,
        digest=meta["digest"],
        version=version,
        arm="adaptive",
        temperature=0,
        seed=42,
        num_predict=128,
        rows=rows,
    )
    (OUT / "answers.json").write_text(
        json.dumps(output, indent=2) + "\n", encoding="utf8", newline="\n"
    )


if __name__ == "__main__":
    main()
