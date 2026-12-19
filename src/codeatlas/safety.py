"""Shared intake and diagnostic policy. Never evaluate a repository file."""

import re
from pathlib import Path

NAMES = re.compile(
    r"secret|credential|password|private[_-]?key|api[_-]?key|(^|[./_-])tokens?([./_-]|$)",
    re.I,
)
SECRETS = re.compile(
    r"-----BEGIN [^-\r\n]{0,40}PRIVATE KEY-----|(?:gh[pousr]_|github_pat_|AKIA|ASIA|sk-|xox[baprs]-)[\w-]{12,}"
    r"|(?:postgres(?:ql)?|rediss?|https?)://[^/\s:@]+:[^/\s@]+@"
    r"|(?:password|passwd|secret|access[_-]?token|api[_-]?key)\s*['\"]?\s*[:=]\s*['\"][^'\"\r\n]{6,}['\"]"
    r"|bearer\s+[\w.-]{12,}",
    re.I,
)


def sensitive(raw: bytes) -> bool:
    return bool(SECRETS.search(raw.decode("latin1"))) or b"PRIVATE KEY-----" in raw


def member(path: str) -> bool:
    parts = path.split("/")
    return (
        len(path) <= 1024
        and len(parts) <= 48
        and not re.search(r"[:\\\x00-\x1f\x7f]", path)
        and all(
            p not in {"", ".", ".."} and len(p) <= 255 and not p.endswith((" ", "."))
            for p in parts
        )
    )


def linked(path: Path) -> bool:
    full = path.absolute()
    return any(p.is_symlink() or p.is_junction() for p in (full, *full.parents))
