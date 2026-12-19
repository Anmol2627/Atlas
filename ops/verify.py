"""Check a local production-profile deployment without printing credentials."""

import os
import time
from pathlib import Path

import httpx
from dotenv import dotenv_values


def main() -> None:
    values = dotenv_values(Path(os.getenv("ATLAS_STACK_ENV", ".phase11.env")))
    secret = values["GRAFANA_PASSWORD"]
    assert secret
    with httpx.Client(trust_env=False, timeout=15) as client:
        api = "http://127.0.0.1:8011"
        assert client.get(api + "/ready").raise_for_status().json()["status"] == "ready"
        assert "CodeAtlas" in client.get(api + "/").raise_for_status().text
        denial = client.get(api + "/v1/workspace")
        assert denial.status_code == 401 and len(denial.headers["x-request-id"]) == 32
        assert (
            "atlas_api_errors_total"
            in client.get(api + "/metrics").raise_for_status().text
        )
        grafana = "http://127.0.0.1:3011/api/"
        for name in ("service", "pipeline"):
            dashboard = (
                client.get(
                    grafana + "dashboards/uid/codeatlas-" + name, auth=("admin", secret)
                )
                .raise_for_status()
                .json()["dashboard"]
            )
            assert dashboard["panels"]
            print(dashboard["title"], len(dashboard["panels"]), "panels")
        for _ in range(10):

            def query(expr: str) -> list[float]:
                rows = (
                    client.get(
                        "http://127.0.0.1:9091/api/v1/query", params={"query": expr}
                    )
                    .raise_for_status()
                    .json()["data"]["result"]
                )
                return [float(row["value"][1]) for row in rows]

            if (
                sorted(query('up{job="codeatlas"}')) == [1, 1]
                and sum(query('atlas_api_errors_total{status="401"}')) >= 1
            ):
                assert query('atlas_queue_depth{instance="api:8000"}')[0] >= 0
                print(
                    "Readiness, UI, access denial, correlation ID, queue and both scrape targets verified."
                )
                return
            time.sleep(5)
    raise RuntimeError("Scrape verification timed out")


if __name__ == "__main__":
    main()
