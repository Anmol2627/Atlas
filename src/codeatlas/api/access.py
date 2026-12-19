"""Server-side source registry and hashed bearer grants."""

import hashlib
import hmac
import os
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from codeatlas.safety import linked
from codeatlas.sync.index import identity

from .contracts import Alias, Failure

Role = Literal["read", "write", "admin"]


class Registry(BaseModel):
    repositories: dict[Alias, str]
    grants: dict[str, dict[Alias, Role]]

    def authenticate(self, token: str) -> dict[str, Role]:
        if token and len(token) <= 256:
            fingerprint = hashlib.sha256(token.encode()).hexdigest()
            for key, grant in self.grants.items():
                if hmac.compare_digest(key, fingerprint):
                    return grant
        raise Failure(401, "invalid_key")

    def authorize(self, token: str, alias: str, role: Role = "read") -> str:
        roles = self.authenticate(token)
        levels = {"read": 1, "write": 2, "admin": 3}
        if (
            alias not in self.repositories
            or alias not in roles
            or levels[roles[alias]] < levels[role]
        ):
            raise Failure(403, "repository_forbidden")
        source = self.repositories[alias]
        if not source.startswith("https://") and linked(Path(source)):
            raise Failure(403, "unsafe_repository")
        return source


def settings() -> Registry:
    import json

    try:
        registry = Registry(
            repositories=json.loads(os.getenv("ATLAS_REPOS", "{}")),
            grants=json.loads(os.getenv("ATLAS_GRANTS", "{}")),
        )
        seen = set()
        for source in registry.repositories.values():
            if not (source.startswith("https://") or Path(source).is_absolute()):
                raise ValueError
            if not source.startswith("https://") and (
                source.startswith(("//", "\\")) or linked(Path(source))
            ):
                raise ValueError
            key = identity(source)
            if key in seen:
                raise ValueError
            seen.add(key)
        if any(len(bytes.fromhex(k)) != 32 for k in registry.grants):
            raise ValueError
        return registry
    except (TypeError, ValueError):
        raise RuntimeError("Invalid repository or grant configuration") from None
