"""Download pinned weight data only. No model repository Python is executed."""

import hashlib
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx
from huggingface_hub import try_to_load_from_cache

MODELS = {
    "code": (
        "nomic-ai/CodeRankEmbed",
        "3c4b60807d71f79b43f3c4363786d9493691f8b1",
        "model.safetensors",
        "827529bcd58aef0d9082e66eeff7e7d53a02f62bd005f841a26b3d3e2fb17ebe",
    ),
    "bge": (
        "BAAI/bge-m3",
        "5617a9f61b028005a4858fdac845db406aefb181",
        "pytorch_model.bin",
        "b5e0ce3470abf5ef3831aa1bd5553b486803e83251590ab7ff35a117cf6aad38",
    ),
}


def download(name: str) -> None:
    repo, revision, file, digest = MODELS[name]
    dest = Path("data/models") / revision
    dest.mkdir(parents=True, exist_ok=True)
    base = f"https://huggingface.co/{repo}/resolve/{revision}/"
    with httpx.Client(follow_redirects=True, timeout=90) as client:
        for item in ["tokenizer.json", "config.json"]:
            if not (dest / item).exists():
                res = client.get(base + item)
                res.raise_for_status()
                (dest / item).write_bytes(res.content)
        cached = try_to_load_from_cache(repo, file, revision=revision)
        if isinstance(cached, str):
            with open(cached, "rb") as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
                    raise ValueError("Weight checksum mismatch")
            print("Verified cached weights", revision)
            return
        url = base + file + "?download=true"
        total = int(
            client.get(url, headers={"Range": "bytes=0-7"})
            .headers["content-range"]
            .split("/")[-1]
        )
        step = 8 * 1024 * 1024
        partial = dest / (file + ".part")
        if (dest / file).exists():
            return

        def get(start: int) -> bytes:
            end = min(start + step, total) - 1
            for _ in range(4):
                try:
                    response = client.get(
                        url, headers={"Range": f"bytes={start}-{end}"}
                    )
                    if (
                        response.status_code == 206
                        and response.headers["content-range"]
                        == f"bytes {start}-{end}/{total}"
                        and len(response.content) == end - start + 1
                    ):
                        return response.content
                except httpx.HTTPError:
                    continue
            raise ValueError(f"Range failed at {start}")

        with partial.open("ab") as out, ThreadPoolExecutor(4) as pool:
            while out.tell() < total:
                pos = out.tell()
                for data in pool.map(get, range(pos, min(total, pos + step * 4), step)):
                    out.write(data)
                print(out.tell(), total, flush=True)
        with partial.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
                raise ValueError("Weight checksum mismatch")
        partial.rename(dest / file)


if __name__ == "__main__":
    download(sys.argv[1])
