"""Bounded, read-only Git snapshots. No checkout, hooks or archive extraction."""

import http.client
import io
import ipaddress
import json
import os
import re
import socket
import ssl
import stat
import subprocess
import zipfile
from pathlib import Path
from urllib.parse import quote

from codeatlas.safety import linked, member

from . import LIMIT
from .models import Repository

MAX = 32 * 1024 * 1024
type Entries = dict[str, bytes | None]


def github(url: str) -> str:
    match = re.fullmatch(
        r"https://github\.com/([a-zA-Z0-9][a-zA-Z0-9-]{0,38})/([a-zA-Z0-9_.-]{1,104})/?",
        url,
    )
    if not match or match[2].removesuffix(".git") in {"", ".", ".."}:
        raise ValueError("invalid_github_url")
    slug = match[2].removesuffix(".git")
    if len(slug) > 100 or slug.endswith(".") or match[1].endswith("-"):
        raise ValueError("invalid_github_url")
    return match[1] + "/" + slug


def fetch(host: str, path: str) -> bytes:
    if host not in {"api.github.com", "codeload.github.com"}:
        raise ValueError("invalid_host")
    # Connect to the validated IPv4 address, retaining TLS hostname verification.
    ip = socket.gethostbyname(host)
    address = ipaddress.IPv4Address(ip)
    if (
        not address.is_global
        or address.is_multicast
        or address.is_reserved
        or address.is_loopback
        or address.is_link_local
    ):
        raise ValueError("unsafe_address")
    conn = http.client.HTTPSConnection(host, timeout=25)
    try:
        with socket.create_connection((ip, 443), timeout=25) as sock:
            conn.sock = ssl.create_default_context().wrap_socket(
                sock, server_hostname=host
            )
            conn.request(
                "GET", path, headers={"User-Agent": "CodeAtlas", "Connection": "close"}
            )
            response = conn.getresponse()
            if response.status != 200:
                raise ValueError(f"github_http_{response.status}")
            data = response.read(MAX + 1)
            if len(data) > MAX:
                raise ValueError("archive_limit")
            return data
    finally:
        conn.close()


def remote(
    url: str, branch: str | None = None, revision: str | None = None
) -> tuple[Repository, Entries]:
    slug = github(url)
    base = "/repos/" + slug
    if not branch and not revision:
        branch = str(json.loads(fetch("api.github.com", base))["default_branch"])
    if branch and any(p in ("", ".", "..") for p in branch.split("/")):
        raise ValueError("invalid_branch")
    sha = (
        revision
        or json.loads(
            fetch("api.github.com", base + "/branches/" + quote(branch or "", safe=""))
        )["commit"]["sha"]
    )
    repo = Repository(
        identity="https://github.com/" + slug.lower(), branch=branch, commit=sha
    )
    data = fetch("codeload.github.com", f"/{slug}/zip/{repo.commit}")
    entries: Entries = {}
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        if (
            len(archive.filelist) > 10000
            or sum(f.file_size for f in archive.filelist) > MAX
        ):
            raise ValueError("archive_limit")
        for info in archive.filelist:
            if info.is_dir() or stat.S_ISLNK(info.external_attr >> 16):
                continue
            path = info.filename.partition("/")[2]
            if (
                not member(info.filename)
                or not member(path)
                or info.flag_bits & 1
                or any(p in {"", ".", ".."} for p in path.split("/"))
                or path in entries
            ):
                raise ValueError("invalid_member")
            entries[path] = archive.read(info) if info.file_size <= LIMIT else None
    return repo, entries


def raise_io(exc: OSError) -> None:
    raise exc


def git_command(root: Path) -> tuple[list[str], dict[str, str]]:
    if not root.is_dir() or not (root / ".git").is_dir() or linked(root / ".git"):
        raise ValueError("expected_local_git_root")
    metadata = root / ".git"
    if (metadata / "objects/info/alternates").exists() or (
        metadata / "commondir"
    ).exists():
        raise ValueError("external_git_storage")
    count = 0
    for folder, dirs, files in metadata.walk(on_error=raise_io):
        count += len(dirs) + len(files)
        if count > 100000 or any(
            (folder / n).is_symlink() or (folder / n).is_junction()
            for n in dirs + files
        ):
            raise ValueError("unsafe_git_storage")
    env = {
        k: v
        for k, v in os.environ.items()
        if k.upper() in {"PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "LANG"}
    }
    env.update(
        GIT_CONFIG_NOSYSTEM="1",
        GIT_CONFIG_GLOBAL=os.devnull,
        GIT_ALLOW_PROTOCOL="",
        GIT_TERMINAL_PROMPT="0",
    )
    cmd = [
        "git",
        "--no-pager",
        "--no-replace-objects",
        "--no-lazy-fetch",
        "-c",
        "core.fsmonitor=false",
        "-c",
        "core.hooksPath=" + os.devnull,
        "-c",
        "protocol.allow=never",
        "-C",
        str(root.resolve()),
    ]

    return cmd, env


def local(root: Path, revision: str | None = None) -> tuple[Repository, Entries]:
    cmd, env = git_command(root)

    def run(*args: str, stdin: bytes = b"") -> bytes:
        return subprocess.run(
            [*cmd, *args],
            input=stdin,
            capture_output=True,
            check=True,
            env=env,
            timeout=30,
        ).stdout

    ref = run("rev-parse", "--abbrev-ref", "HEAD").decode().strip()
    sha = (
        run("rev-parse", "--verify", (revision or "HEAD") + "^{commit}")
        .decode()
        .strip()
    )
    if revision:
        ref = "HEAD"
    repo = Repository(
        identity=root.resolve().as_uri(),
        branch=None if ref == "HEAD" else ref,
        commit=sha,
    )
    records = run("ls-tree", "-rlz", sha).split(b"\0")
    if len(records) > 10001:
        raise ValueError("file_limit")
    entries: Entries = {}
    wanted = []
    total = 0
    for record in records[:-1]:
        meta, raw_path = record.split(b"\t", 1)
        mode, kind, oid, size = meta.split()
        if kind != b"blob" or mode == b"120000":
            continue
        path = raw_path.decode()
        if not member(path):
            raise ValueError("unsafe_path")
        if int(size) > LIMIT:
            entries[path] = None
            continue
        total += int(size)
        if total > MAX:
            raise ValueError("snapshot_limit")
        wanted.append((path, oid, int(size)))
    blobs = io.BytesIO(
        run("cat-file", "--batch", stdin=b"".join(oid + b"\n" for _, oid, _ in wanted))
    )
    for path, oid, length in wanted:
        if blobs.readline().split() != [oid, b"blob", str(length).encode()]:
            raise ValueError("invalid_blob")
        entries[path] = blobs.read(length)
        if blobs.read(1) != b"\n":
            raise ValueError("truncated_blob")
    return repo, entries


def snapshot(
    source: str, branch: str | None = None, revision: str | None = None
) -> tuple[Repository, Entries]:
    if revision and not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", revision):
        raise ValueError("invalid_revision")
    if "://" in source:
        return remote(source, branch, revision)
    if source.startswith(("\\", "//", "git@")) or (
        ":" in source and not re.match(r"^[A-Za-z]:[\\/]", source)
    ):
        raise ValueError("invalid_source")
    return local(Path(source), revision)
