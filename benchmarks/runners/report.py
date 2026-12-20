"""Recompute each aggregate from file rankings. Reject partial and mixed runs."""

import json
import os
import random
from hashlib import sha256
from math import ceil, isclose, isfinite
from pathlib import Path
from statistics import mean, median

from sources import CFG, DATA, PINS, ROOT

from atlas.evaluation.ranking import ranking_metrics

ARMS = ["fixed", "ast", "hybrid", "rerank", "adaptive"]
OUT = Path(os.getenv("ATLAS_RESULTS", "benchmarks/results/v1"))


def percentile(values, p):
    return sorted(values)[ceil(len(values) * p) - 1]


def metrics(x, gold):
    paths = x["paths"]
    if len(set(paths)) != len(paths) or len(paths) > CFG["candidates"]:
        raise ValueError("expected unique file ranking")
    if not 0 <= x["tokens"] <= CFG["budget"] or not isfinite(x["ms"]) or x["ms"] < 0:
        raise ValueError("invalid measurement")
    a = ranking_metrics(paths, set(gold), 5)
    b = ranking_metrics(paths, set(gold), 10)
    cites = x["citations"]
    # Extractive answer = first cited file. A missing answer counts as wrong.
    return dict(
        r5=a["recall"],
        r10=b["recall"],
        mrr=b["mrr"],
        ndcg=b["ndcg"],
        top1=int(bool(paths and paths[0] in gold)),
        correct=int(bool(cites and cites[0][0] in gold)),
        answered=int(bool(cites)),
        supported=int(bool(cites and cites[0][-1] and cites[0][0] in paths)),
        tokens=x["tokens"],
        ms=x["ms"],
        valid=sum(c[-1] for c in cites),
        citations=len(cites),
        graph=x["graph"],
    )


def interval(rows, arm, baseline="fixed"):
    # Paired cluster bootstrap. Keep all queries from each sampled project.
    groups = []
    for slug in CFG["test"]:
        vals = [r[arm]["r10"] - r[baseline]["r10"] for r in rows if r["repo"] == slug]
        groups.append((sum(vals), len(vals)))
    rng = random.Random(CFG["seed"])
    draws = []
    for _ in range(CFG["bootstrap"]):
        sample = rng.choices(groups, k=len(groups))
        draws.append(100 * sum(a for a, _ in sample) / sum(b for _, b in sample))
    return [percentile(draws, p) for p in (0.025, 0.975)]


def main():
    qfile = DATA / "questions.jsonl"
    questions = list(map(json.loads, qfile.read_bytes().splitlines()))
    pins = json.loads(PINS.read_bytes())
    rows = []
    runs = []
    for slug in CFG["test"]:
        data = json.loads((OUT / (slug.replace("/", "-") + ".json")).read_bytes())
        expected = [q for q in questions if q["repo"] == slug]
        if (
            data["repo"] != slug
            or data["source"] != pins[slug]
            or data["questions_sha256"] != sha256(qfile.read_bytes()).hexdigest()
            or data["config_sha256"]
            != sha256((ROOT / "configs/release.toml").read_bytes()).hexdigest()
        ):
            raise ValueError(slug)
        for r, q in zip(data.pop("rows"), expected, strict=True):
            if r["id"] != q["id"] or set(r["arms"]) != set(ARMS):
                raise ValueError(r["id"])
            rows.append(
                dict(
                    repo=slug,
                    kind=q["kind"],
                    id=q["id"],
                    **{a: metrics(r["arms"][a], q["gold"]) for a in ARMS},
                )
            )
        runs.append(data)
    if len(rows) != len(questions) or len(set(r["id"] for r in rows)) != len(rows):
        raise ValueError("incomplete")
    if len({(r["model"], r["rerank"], r["torch"], r["device"]) for r in runs}) != 1:
        raise ValueError("mixed models")
    lines = [
        "# Atlas measured results",
        "",
        f"{len(rows)} held-out questions on {len(pins)} repositories, {sum(p['files'] for p in pins.values())} Python files and {sum(p['lines'] for p in pins.values()):,} physical lines including tests, comments and blanks.",
        "",
        "## File localization",
        "",
        "|Arm|R@5|R@10|MRR@10|nDCG@10|Top 1|Median ms|p95 ms|Mean tokens|95% paired R@10 change vs fixed (pp)|",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    bars = []
    answers = []
    summary = {}
    for i, arm in enumerate(ARMS):
        items = [r[arm] for r in rows]
        avg = {k: mean(x[k] for x in items) for k in items[0]}
        times = [x["ms"] for x in items]
        lo, hi = interval(rows, arm)
        avg.update(median=median(times), p95=percentile(times, 0.95), interval=[lo, hi])
        summary[arm] = avg
        lines.append(
            f"|{arm}|"
            + "".join(f"{avg[k]:.3f}|" for k in ["r5", "r10", "mrr", "ndcg", "top1"])
            + f"{avg['median']:.1f}|{avg['p95']:.1f}|{avg['tokens']:.1f}|{lo:+.2f} to {hi:+.2f}|"
        )
        y = 50 + i * 45
        bars.append(
            f'<text x="20" y="{y}">{arm}</text><rect x="120" y="{y - 17}" width="{avg["r10"] * 450:.2f}" height="21" rx="3" fill="#087f78"/><text x="585" y="{y}">{avg["r10"]:.1%}</text>'
        )

        def total(k, items=items):
            return sum(x[k] for x in items)

        answers.append(
            f"|{arm}|{total('correct')}/{len(rows)}|{total('supported')}/{total('answered')}|{total('valid')}/{total('citations')}|"
        )
    lines += [
        "",
        "![File recall at ten](recall.svg)",
        "",
        "## Recall at ten by task",
        "",
        "|Task|N|" + "|".join(ARMS) + "|",
        "|---|---:|" + "---:|" * 5,
    ]
    for kind in sorted({r["kind"] for r in rows}):
        group = [r for r in rows if r["kind"] == kind]
        lines.append(
            f"|{kind}|{len(group)}|"
            + "".join(f"{mean(r[a]['r10'] for r in group):.3f}|" for a in ARMS)
        )
    lines += [
        "",
        "## Paired changes from hybrid",
        "",
        "Worse and better count strict changes in file Recall@10. The final column lists the five largest drops, breaking ties by question ID.",
        "",
        "|Arm|Better|Tied|Worse|Change (pp)|95% paired interval (pp)|Worst IDs|",
        "|---|---:|---:|---:|---:|---:|---|",
    ]
    for arm in ("rerank", "adaptive"):
        deltas = sorted((r[arm]["r10"] - r["hybrid"]["r10"], r["id"]) for r in rows)
        lo, hi = interval(rows, arm, "hybrid")
        worst = [str(i) for delta, i in deltas if delta < 0][:5]
        lines.append(
            f"|{arm}|{sum(x > 0 for x, _ in deltas)}|{sum(x == 0 for x, _ in deltas)}|{sum(x < 0 for x, _ in deltas)}|{100 * mean(x for x, _ in deltas):+.2f}|{lo:+.2f} to {hi:+.2f}|{', '.join(worst)}|"
        )
    lines += [
        "",
        "## Repository sensitivity",
        "",
        "Graph use counts questions with a graph contribution among adaptive candidates. Latency is p95 for adaptive retrieval.",
        "",
        "|Repository|Questions|Fixed chunks|AST chunks|Hybrid R@10|Adaptive R@10|Graph use|p95 ms|",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for run in runs:
        group = [x for x in rows if x["repo"] == run["repo"]]
        lines.append(
            f"|{run['repo']}|{len(group)}|{run['chunks']['fixed']}|{run['chunks']['ast']}|{mean(x['hybrid']['r10'] for x in group):.3f}|{mean(x['adaptive']['r10'] for x in group):.3f}|{sum(x['adaptive']['graph'] > 0 for x in group)}|{percentile([x['adaptive']['ms'] for x in group], 0.95):.1f}|"
        )
    lines += [
        "",
        "## Extractive file answers",
        "",
        "|Arm|Correct file / questions|Supported / answered|Valid spans / citations|",
        "|---|---:|---:|---:|",
        *answers,
        "",
        "## Validation on 60 declaration queries",
        "",
        "|Chunker|Encoder|Hit@5|MRR@5|p95 ms|Chunks/s|Process MiB|",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    reference = None
    for pair in CFG["validation"]:
        d = json.loads(
            (OUT / ("validation-" + pair.replace(" ", "-") + ".json")).read_bytes()
        )
        s = d["summary"]
        rows_v = d["results"]
        labels = [(x["query"], x["path"], x["byte"]) for x in rows_v]
        if reference is None:
            reference = labels
        if (
            labels != reference
            or s["commit"] != "38a26e64cb4527d8130cc1c64bb182cd3841946e"
        ):
            raise ValueError("changed validation set")
        ranks = [x["rank"] for x in rows_v]
        if (
            not ranks
            or any(r < 0 or r > 5 for r in ranks)
            or not isclose(s["hit5"], mean(r > 0 for r in ranks))
            or not isclose(s["mrr5"], mean(1 / r if r else 0 for r in ranks))
        ):
            raise ValueError("invalid validation scores")
        if (
            len(d["results"]) != 60
            or s["split"] != "validation"
            or s["strategy"] + " " + s["model"] != pair
        ):
            raise ValueError(pair)
        lines.append(
            f"|{s['strategy']}|{s['model']}|{s['hit5']:.3f}|{s['mrr5']:.3f}|{s['p95_ms']:.1f}|{s['chunks_per_second']:.2f}|{s['peak_mib']:.1f}|"
        )
    lines += [
        "",
        "## Index equivalence",
        "",
        "|Changed|Full s|Incremental s|Reuse|Speedup|Equivalent|",
        "|---:|---:|---:|---:|---:|---|",
    ]
    changes = json.loads((OUT / "incremental.json").read_bytes())
    if [r["changed_pct"] for r in changes] != [1, 5, 10]:
        raise ValueError("incomplete index comparison")
    for r in changes:
        lines.append(
            f"|{r['changed_pct']}%|{r['full_s']:.2f}|{r['incremental_s']:.2f}|{r['reuse_fraction']:.1%}|{r['speedup']:.2f}x|{r['equivalent']}|"
        )
    lines += [
        "",
        f"Maximum observed process memory {max(r['peak_mib'] for r in runs):.0f} MiB. Peak Torch device allocations {max(r['gpu_peak_mib'] for r in runs):.0f} MiB. See each run for hardware and exact model revisions.",
    ]
    load = json.loads((OUT / "load-v1.json").read_bytes())
    lines += [
        "",
        "## Loopback load test",
        "",
        "|Users|Cache enabled|Requests|RPS|p50 ms|p95 ms|p99 ms|Error %|Server MiB|",
        "|---:|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for stage in load["stages"]:
        lines.append(
            "|"
            + "|".join(
                str(stage[k])
                for k in (
                    "users",
                    "cached",
                    "requests",
                    "rps",
                    "p50_ms",
                    "p95_ms",
                    "p99_ms",
                    "error_pct",
                    "peak_rss_mib",
                )
            )
            + "|"
        )
    if [(r["users"], r["cached"]) for r in load["stages"]] != [
        (10, False),
        (10, True),
        (25, True),
        (50, True),
    ]:
        raise ValueError("incomplete load test")
    if (OUT / "answers.json").is_file():
        generated = json.loads((OUT / "answers.json").read_bytes())
        predictions = generated["rows"]
        semantic = [q for q in questions if q["kind"] == "semantic"]
        if [(x["id"], x["expected"]) for x in predictions] != [
            (q["id"], q["anchor"].split()[-1]) for q in semantic
        ]:
            raise ValueError("partial answer set")
        for x in predictions:
            if x["correct"] != (x["prediction"] == x["expected"]):
                raise ValueError("mismatched prediction")
        answered = sum(x["cited"] for x in predictions)
        lines += [
            "",
            "## Local symbol answers",
            "",
            f"{generated['model']} via Ollama {generated['version']}, adaptive evidence, {len(predictions)} semantic questions.",
            "",
            "|Expected declaration available|Exact answers|Emitted answers|Declared in cited span|Valid spans on emitted answers|",
            "|---:|---:|---:|---:|---:|",
            f"|{sum(x['available'] for x in predictions)}|{sum(x['correct'] for x in predictions)}|{answered}|{sum(x['supported'] for x in predictions)}|{answered}|",
        ]
    (OUT / "summary.json").write_text(
        json.dumps(summary, indent=2) + "\n", encoding="utf8", newline="\n"
    )
    (OUT / "tables.md").write_text(
        "\n".join(lines) + "\n", encoding="utf8", newline="\n"
    )
    (OUT / "recall.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 680 265" font-family="sans-serif" fill="#183448"><title>Atlas file Recall at 10</title><rect width="680" height="265" fill="#f3faf9"/><text x="20" y="21" font-weight="bold">File Recall@10</text>'
        + "".join(bars)
        + "</svg>\n",
        encoding="utf8",
        newline="\n",
    )
    print("\n".join(lines))


if __name__ == "__main__":
    main()
