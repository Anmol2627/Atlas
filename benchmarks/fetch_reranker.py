"""Run explicitly to populate the offline BGE artifact directory."""

import hashlib

from huggingface_hub import snapshot_download

from codeatlas.retrieval.rerank import MODEL, REVISION, ROOT

if __name__ == "__main__":
    snapshot_download(
        MODEL,
        revision=REVISION,
        local_dir=ROOT,
        token=False,
        allow_patterns=[
            "model.safetensors",
            "config.json",
            "tokenizer.json",
            "tokenizer_config.json",
            "special_tokens_map.json",
        ],
    )
    for name, expected in {
        "model.safetensors": "d9e3e081faff1eefb84019509b2f5558fd74c1a05a2c7db22f74174fcedb5286",
        "tokenizer.json": "69564b696052886ed0ac63fa393e928384e0f8caada38c1f4864a9bfbf379c15",
    }.items():
        with (ROOT / name).open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
                raise ValueError(f"Unexpected digest for {name}")
    print("Verified", MODEL, REVISION)
