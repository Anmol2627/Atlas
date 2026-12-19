from typing import Any

from langchain_huggingface import HuggingFaceEmbeddings

MODEL = "sentence-transformers/all-MiniLM-L6-v2"
REVISION = "c9745ed1d9f207416be6d2e6f8de32d1f16199bf"


class Encoder(HuggingFaceEmbeddings):
    def __init__(self) -> None:
        import torch

        torch.set_num_threads(2)
        super().__init__(
            model_name=MODEL,
            model_kwargs={
                "revision": REVISION,
                "device": "cpu",
                "model_kwargs": {"use_safetensors": True},
            },
            encode_kwargs={"normalize_embeddings": True},
        )

    @property
    def tokenizer(self) -> Any:
        from transformers import AutoTokenizer

        return AutoTokenizer.from_pretrained(MODEL, revision=REVISION, use_fast=True)
