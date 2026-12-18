from pathlib import Path

import pytest

from codeatlas.chunking import SourceSplitter
from codeatlas.embeddings import Encoder
from codeatlas.ingestion import SourceLoader
from codeatlas.retrieval import connect, index, search


def test_round_trip(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("QDRANT_PATH", str(tmp_path / "store"))
    monkeypatch.setenv("QDRANT_MODE", "local")
    model = Encoder()
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "repeat.py").write_text("foo bar\nfoo bar\nfoo bar")
    docs = SourceSplitter(model.tokenizer, 4, 2).split_documents(
        SourceLoader(repo).load()
    )
    assert [d.page_content for d in docs] == ["foo bar\nfoo bar"] * 2
    assert [(d.metadata["start"], d.metadata["end"]) for d in docs] == [(1, 2), (2, 3)]
    db = connect()
    try:
        name = index(db, model, Path("benchmarks/corpus"))
    finally:
        db.close()
    db = connect()
    try:
        hits = search(db, model, name, "Convert Fahrenheit to Celsius", 3)
        assert len(hits) == 3
        best = hits[0][0]
        assert (best.path, best.start, best.end) == ("celsius.py", 1, 2)
        assert "fahrenheit" in best.text
        from qdrant_client import models

        legacy = name.replace("_lc_", "_")
        db.create_collection(
            legacy,
            vectors_config=models.VectorParams(
                size=384, distance=models.Distance.COSINE
            ),
        )
        db.upsert(
            legacy,
            points=[
                models.PointStruct(
                    id=1,
                    vector=model.embed_query("old"),
                    payload={"path": "old.py", "text": "old", "start": 1, "end": 1},
                )
            ],
        )
        assert search(db, model, legacy, "old", 1)[0][0].path == "old.py"
    finally:
        db.close()
