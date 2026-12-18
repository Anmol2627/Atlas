import hashlib
import json
import sqlite3
from dataclasses import dataclass
from itertools import batched
from pathlib import Path
from typing import Any, Protocol

from langchain_core.embeddings import Embeddings

from . import MODEL, REVISION, Encoder


@dataclass(frozen=True)
class Spec:
    model: str
    revision: str
    dimension: int
    limit: int
    prefix: str = ""


SPECS = {
    "mini": Spec(MODEL, REVISION, 384, 256),
    "bge": Spec("BAAI/bge-m3", "5617a9f61b028005a4858fdac845db406aefb181", 1024, 8192),
    "code": Spec(
        "nomic-ai/CodeRankEmbed",
        "3c4b60807d71f79b43f3c4363786d9493691f8b1",
        768,
        8192,
        "Represent this query for searching relevant code: ",
    ),
}


class EmbeddingProvider(Protocol):
    spec: Spec

    def embed_query(self, text: str) -> list[float]: ...
    def embed_documents(self, texts: list[str]) -> list[list[float]]: ...


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


class Provider(Embeddings):
    def __init__(
        self,
        name: str,
        batch: int = 4,
        cache: Path | None = None,
        backend: Embeddings | None = None,
    ) -> None:
        if batch < 1:
            raise ValueError("positive batch required")
        self.spec = SPECS[name]
        self.namespace = digest(f"v1|{self.spec!r}|cpu-fp32-normalized")
        self.batch = batch
        self.backend = backend or (Encoder() if name == "mini" else Dense(self.spec))
        self.cache = cache
        self.hits = 0

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return self.run(texts, False)

    def embed_query(self, text: str) -> list[float]:
        return self.run([self.spec.prefix + text], True)[0]

    def run(self, texts: list[str], query: bool) -> list[list[float]]:
        import math

        keys = [digest(f"{self.namespace}|{query}|{t}") for t in texts]
        vectors: dict[str, list[float]] = {}
        db = None
        if self.cache:
            self.cache.parent.mkdir(exist_ok=True, parents=True)
            db = sqlite3.connect(self.cache)
        try:
            if db:
                db.execute(
                    "create table if not exists vectors(key text primary key, vector text)"
                )
                for key in set(keys):
                    row = db.execute(
                        "select vector from vectors where key=?", (key,)
                    ).fetchone()
                    if row:
                        vectors[key] = json.loads(row[0])
                        self.hits += 1
            missing = {
                k: t for k, t in zip(keys, texts, strict=True) if k not in vectors
            }
            for group in batched(missing, self.batch):
                batch = [missing[key] for key in group]
                output = (
                    [self.backend.embed_query(batch[0])]
                    if query
                    else self.backend.embed_documents(batch)
                )
                for key, v in zip(group, output, strict=True):
                    if len(v) != self.spec.dimension or not math.isclose(
                        math.hypot(*v), 1, abs_tol=1e-4
                    ):
                        raise ValueError("invalid embedding")
                    vectors[key] = v
                    if db:
                        db.execute(
                            "insert or replace into vectors values (?,?)",
                            (key, json.dumps(v)),
                        )
            if db:
                db.commit()
            return [vectors[k] for k in keys]
        finally:
            if db:
                db.close()


class Dense(Embeddings):
    """Local CPU inference without importing model-repository Python."""

    def __init__(self, spec: Spec) -> None:
        import torch
        from huggingface_hub import try_to_load_from_cache
        from transformers import (
            PreTrainedTokenizerFast,
            XLMRobertaConfig,
            XLMRobertaModel,
        )

        torch.set_num_threads(2)
        root = Path("data/models") / spec.revision
        file = "pytorch_model.bin" if spec == SPECS["bge"] else "model.safetensors"
        cached = try_to_load_from_cache(spec.model, file, revision=spec.revision)
        weights = Path(cached) if isinstance(cached, str) else root / file
        self.spec = spec
        self.model: Any = None
        self.weights: Any = None
        self.tokenizer = PreTrainedTokenizerFast(
            tokenizer_file=str(root / "tokenizer.json"),
            pad_token="<pad>" if spec == SPECS["bge"] else "[PAD]",
        )
        if spec == SPECS["bge"]:
            config = XLMRobertaConfig.from_json_file(str(root / "config.json"))
            with torch.device("meta"):
                self.model = XLMRobertaModel(config, add_pooling_layer=False)
            state = torch.load(
                weights, weights_only=True, map_location="cpu", mmap=True
            )
            self.model.load_state_dict(
                {
                    k: v
                    for k, v in state.items()
                    if not k.startswith("pooler.") and k != "embeddings.position_ids"
                },
                assign=True,
            )
            self.model.eval()
        else:
            from safetensors.torch import load_file

            self.weights = load_file(str(weights))

    def embed_query(self, text: str) -> list[float]:
        return self.embed_documents([text])[0]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        import torch
        from torch.nn.functional import normalize

        with torch.inference_mode():
            inputs = self.tokenizer(
                texts,
                padding=True,
                truncation=True,
                max_length=self.spec.limit,
                return_tensors="pt",
            )
            ids = inputs.input_ids
            mask = inputs.attention_mask
            if self.model is not None:
                positions = mask.cumsum(-1) * mask + 1
                hidden = self.model(
                    input_ids=ids,
                    attention_mask=mask,
                    position_ids=positions,
                    token_type_ids=torch.zeros_like(ids),
                ).last_hidden_state
            else:
                hidden = nomic(self.weights, ids, mask)
            result: list[list[float]] = normalize(hidden[:, 0].float(), dim=1).tolist()
            return result


def nomic(w: Any, ids: Any, mask: Any) -> Any:
    """CodeRankEmbed's 12 post-norm NomicBERT layers, split-half RoPE and SwiGLU."""
    import torch
    import torch.nn.functional as f

    n, t = ids.shape

    def norm(x: Any, key: str) -> Any:
        return f.layer_norm(x, (768,), w[key + ".weight"], w[key + ".bias"], 1e-12)

    x = norm(
        w["embeddings.word_embeddings.weight"][ids]
        + w["embeddings.token_type_embeddings.weight"][0],
        "emb_ln",
    )
    phase = torch.outer(
        torch.arange(t).float(), 1000 ** (-torch.arange(0, 64, 2).float() / 64)
    )
    cos, sin = phase.cos(), phase.sin()

    def rotate(z: Any) -> Any:
        a, b = z.chunk(2, dim=-1)
        return torch.cat((a * cos - b * sin, a * sin + b * cos), -1)

    for i in range(12):
        p = f"encoder.layers.{i}."
        q, k, v = (
            f.linear(x, w[p + "attn.Wqkv.weight"])
            .view(n, t, 3, 12, 64)
            .permute(2, 0, 3, 1, 4)
        )
        h = f.scaled_dot_product_attention(
            rotate(q), rotate(k), v, attn_mask=mask[:, None, None, :].bool()
        )
        x = norm(
            x
            + f.linear(
                h.transpose(1, 2).reshape(n, t, 768), w[p + "attn.out_proj.weight"]
            ),
            p + "norm1",
        )
        y = f.linear(x, w[p + "mlp.fc11.weight"]) * f.silu(
            f.linear(x, w[p + "mlp.fc12.weight"])
        )
        x = norm(x + f.linear(y, w[p + "mlp.fc2.weight"]), p + "norm2")
    return x
