"""Generate an isolated local Compose environment, never replacing an existing one."""

import hashlib
import secrets
import sys
from pathlib import Path


def main() -> None:
    if not sys.stdout.isatty():
        raise SystemExit("Run in a private terminal.")
    token = secrets.token_hex(32)
    grafana = secrets.token_hex(24)
    with Path(".phase11.env").open("x", encoding="utf8") as env:
        for name in ("POSTGRES_PASSWORD", "NEO4J_PASSWORD", "ATLAS_CACHE_SECRET"):
            print(name + "=" + secrets.token_hex(32), file=env)
        print(
            "ATLAS_DASHBOARD_ADMIN=" + hashlib.sha256(token.encode()).hexdigest(),
            file=env,
        )
        print("GRAFANA_PASSWORD=" + grafana, file=env)
    print("Store in your password manager. Never share the following credentials.")
    print("Dashboard key", token)
    print("Grafana admin password", grafana)


if __name__ == "__main__":
    main()
