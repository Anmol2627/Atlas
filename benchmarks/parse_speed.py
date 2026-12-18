"""Time warmed static parsing and symbol extraction with no network or DB."""

from pathlib import Path
from time import perf_counter

from codeatlas.ingestion.models import LanguageName
from codeatlas.ingestion.parser import parse

languages: list[LanguageName] = ["python", "javascript", "typescript"]
fixtures = [
    (Path(f"tests/fixtures/{lang}.txt").read_bytes(), lang) for lang in languages
]
for raw, lang in fixtures:
    parse(raw, lang)
start = perf_counter()
for _ in range(1000):
    for raw, lang in fixtures:
        parse(raw, lang)
elapsed = perf_counter() - start
print(
    f"3000 files in {elapsed:.4f}s, {3000 / elapsed:.1f} files/s, {sum(len(raw) for raw, _ in fixtures) * 1000 / elapsed / 1048576:.2f} MiB/s"
)
