"""Start the loopback dashboard from a private, interactive terminal."""

import hashlib
import os
import secrets
import sys
from pathlib import Path

import uvicorn
from dotenv import load_dotenv


def main() -> None:
    if not Path("frontend/dist/index.html").is_file():
        raise SystemExit("Build the frontend first. See README.md.")
    load_dotenv(".env")
    if not os.getenv("ATLAS_DASHBOARD_ADMIN"):
        if not sys.stdout.isatty():
            raise SystemExit("Use a private terminal or set ATLAS_DASHBOARD_ADMIN.")
        token = secrets.token_hex(32)
        os.environ["ATLAS_DASHBOARD_ADMIN"] = hashlib.sha256(token.encode()).hexdigest()
        print(
            "Temporary dashboard operator key. Keep private and paste into Connect workspace."
        )
        print(token, flush=True)
    else:
        print("Use the operator key matching ATLAS_DASHBOARD_ADMIN.")
    uvicorn.run(
        "codeatlas.api.http:create_app", factory=True, host="127.0.0.1", port=8000
    )


if __name__ == "__main__":
    main()
