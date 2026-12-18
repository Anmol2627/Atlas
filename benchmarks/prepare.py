"""Fetch pinned benchmark data only. Never import or extract repository code."""

import io
import json
import zipfile
from pathlib import Path

from codeatlas.ingestion.snapshot import MAX, fetch

SETS = {
    "validation": (
        "more-itertools/more-itertools",
        "38a26e64cb4527d8130cc1c64bb182cd3841946e",
    ),
    "test": ("sindresorhus/ts-extras", "ce1c164b52906b77dd76522f2c5ecef12b251087"),
}
for split, (slug, sha) in SETS.items():
    data = fetch("codeload.github.com", f"/{slug}/zip/{sha}")
    files = {}
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        if sum(i.file_size for i in archive.filelist) > MAX:
            raise ValueError("archive too large")
        for member in archive.namelist():
            path = member.partition("/")[2]
            if path == "more_itertools/recipes.py" or (
                path.startswith("source/") and path.endswith(".ts")
            ):
                files[path] = archive.read(member).decode()
    if not files:
        raise ValueError("empty snapshot")
    Path("data").mkdir(exist_ok=True)
    Path(f"data/{split}.json").write_text(
        json.dumps({"repository": slug, "commit": sha, "files": files}), encoding="utf8"
    )
    print(slug, len(files))
