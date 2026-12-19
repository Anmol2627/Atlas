"""Read pinned sources as data only. Regenerate labels independently of retrieval."""

import json
import tomllib
from hashlib import sha256
from pathlib import Path

from atlas.ingestion.models import Report
from atlas.ingestion.pipeline import SnapshotLoader
from atlas.ingestion.snapshot import remote

ROOT = Path("benchmarks")
CFG = tomllib.loads((ROOT / "configs/release.toml").read_text())
DATA = ROOT / "datasets"
CACHE = Path("data/v1")
PINS = DATA / "repos.json"


def encode(obj):
    return (json.dumps(obj, ensure_ascii=True, sort_keys=True) + "\n").encode()


def sources(slug, pin):
    path = CACHE / (slug.replace("/", "-") + ".json")
    if not path.exists():
        repo, entries = remote("https://github.com/" + slug, revision=pin.get("commit"))
        files = {
            d.metadata["path"]: d.page_content
            for d in SnapshotLoader(entries, Report(repository=repo)).lazy_load()
            if d.metadata["path"].endswith(".py")
        }
        path.write_bytes(encode(dict(commit=repo.commit, files=files)))
    raw = path.read_bytes()
    obj = json.loads(raw)
    files = obj["files"]
    meta = dict(
        commit=obj["commit"],
        sha256=sha256(raw).hexdigest(),
        files=len(files),
        lines=sum(len(s.splitlines()) for s in files.values()),
    )
    if pin and pin != meta:
        raise ValueError(slug)
    return meta, files


def fetch():
    CACHE.mkdir(exist_ok=True, parents=True)
    DATA.mkdir(exist_ok=True)
    pins = json.loads(PINS.read_bytes()) if PINS.exists() else {}
    for slug in CFG["test"]:
        pin, files = sources(slug, pins.get(slug, {}))
        print(slug, pin, flush=True)
        pins[slug] = pin
    PINS.write_bytes(encode(pins))


if __name__ == "__main__":
    fetch()
