# CodeAtlas local operations

## Trust boundary

Use a dedicated trusted host and one API process. Compose publishes only loopback ports 8011 (app), 9091 (Prometheus) and 3011 (Grafana). The metrics endpoint, OpenAPI and the bundled experiment summaries are readable locally. The production profile accepts public GitHub registrations only. Never mount an operator's home, Docker socket or untrusted repository into the app. The API and worker require outbound access for public snapshots and initial model downloads. Storage containers use the internal network. Redis and Qdrant trust network isolation. Do not join untrusted workloads to this network.

Run commands from the trusted checkout. Keep .phase11.env outside Git and shared logs. Store the operator key separately. Use hex passwords to avoid URI escaping. Existing Phase 8 volumes are separate. Run the bootstrap only for a fresh installation. It refuses to overwrite the credential file.

```powershell
uv run --no-project --python 3.12 python ops/bootstrap.py
$stack = @('compose','--env-file','.phase11.env','-f','compose.production.yaml')
docker @stack config --quiet
uv run --no-project --python 3.12 python ops/build.py
docker @stack up -d --no-build
docker @stack ps -a
Invoke-RestMethod http://127.0.0.1:8011/health
Invoke-RestMethod http://127.0.0.1:8011/ready
Invoke-RestMethod http://127.0.0.1:9091/api/v1/targets
```

Wait for the migration to exit successfully and services to become healthy. The first startup can take minutes. Open http://127.0.0.1:8011 and use the bootstrap key. Grafana is at http://127.0.0.1:3011 with user admin. Check CodeAtlas service and CodeAtlas pipeline. No traffic means some series have no samples. The worker exposes 9101 only within Compose. An idle worker endpoint alone cannot prove that jobs are making progress. Submit a small job and verify publication. /ready checks dependencies and grants, not model downloads.

If the API key is lost, replace only the dashboard digest with the SHA-256 hex digest of a new high-entropy key and recreate the API. Changing database passwords in the env file alone does not rotate initialized volumes. Coordinate database-side changes first. Rebuild existing indexes under the new secret policy before enabling readers. Purge old unmanaged snapshots separately with explicit authorization.

The builder stages only the Python source, dependency locks, frontend source and selected experiment files in a fresh temporary directory. It avoids scanning local databases, Windows caches and credentials. Never pass secrets through build arguments.

## Diagnose a failure

- Capture X-Request-ID from the response. Filter API and worker events by request_id. A successful submission passes the ID to RQ job metadata. A timeout can leave native work occupying one of four threads. Inspect queue depth, HTTP errors and p95 together.
- A 429 includes Retry-After. Use jittered retries for idempotent reads. On 413 shrink the body, requested range or page. On 409 refresh the commit before retrying. On 503 check Redis, storage, worker capacity and model files. A queue depth of -1 means Redis could not be read.
- On a failed build keep the previous published head, resolve the dependency or resource issue and retry the same sync. A subsequent sync collects abandoned versions. Do not flush the shared Redis database.
- The API drains read tasks and closes storage clients on shutdown. Stop new writes, wait for active jobs to finish and stop the worker before taking storage offline. Long-running jobs can exceed the shutdown grace period. Only retry once the published SHA is checked.

## Offline backup and restore

Check container exit status and logs before copying data. A forced exit during a database stop can leave a crash-consistent snapshot. Bring the service back up for recovery and stop cleanly before proceeding. The isolated check needed a longer Neo4j shutdown grace period.

Use an access-controlled encrypted disk. These archives contain code, credentials and trusted queue state. Verify the project name with docker compose ls. The following example assumes the default codeatlas-local project and an initialized stack. Pause writers, let the queue drain and verify no worker is busy. Plan downtime. Keep the image digests, matching source revision, .phase11.env and operator key in protected storage.

```powershell
$backup = (New-Item -ItemType Directory -Path ("atlas-backup-" + [guid]::NewGuid())).FullName
docker @stack stop api worker
docker @stack stop
$volumes = 'metadata','vectors','graph','queue','runtime','metrics','grafana'
foreach ($name in $volumes) {
    $v = "codeatlas-local_$name"
    docker volume inspect $v --format '{{.Name}}'
    if ($LASTEXITCODE) { throw "Missing volume $v" }
    docker run --rm --network none -v "${v}:/source:ro" -v "${backup}:/backup" postgres:16.11 tar -C /source -czf "/backup/$name.tgz" .
    if ($LASTEXITCODE) { throw "Backup failed for $v" }
}
Get-FileHash "$backup/*.tgz" | Select-Object Hash,Path
docker @stack up -d
```

Keep the archive hashes separately. Verify each hash before recovery and use a separate trusted recovery host with the same architecture, database versions, project files and environment. Never unpack an untrusted archive. Use a fresh project name with no existing volumes. Do not point the restoration at the running source stack. Restore all data volumes from the same stopped point in time.

```powershell
$restore = @('compose','--env-file','.phase11.env','-p','atlas-restore','-f','compose.production.yaml')
uv run --no-project --python 3.12 python ops/build.py
docker @restore create
foreach ($name in $volumes) {
    $v = "atlas-restore_$name"
    docker volume inspect $v --format '{{.Name}}'
    if ($LASTEXITCODE) { throw "Missing volume $v" }
    docker run --rm --network none -v "${v}:/target" -v "${backup}:/backup:ro" postgres:16.11 tar -C /target -xzf "/backup/$name.tgz"
    if ($LASTEXITCODE) { throw "Restore failed for $v" }
}
docker @restore up -d
```

Before admitting users verify migration status, readiness, scrape targets, expected aliases and SHA values, a known search, exact source lines, graph traversal and a denied repository request. Reindex from trusted source commits if a derived index is inconsistent. Keep the original backups until the replacement passes checks. These are procedures for an operator drill. No recovery time or data-loss guarantee is claimed.

## Monitoring and rollout

Use p95 and p99 over a window with enough successful observations. Check error counters in the same interval. Grafana histogram estimates are bucketed. Locust reports nearest-rank observations instead. Never add user queries, API keys or paths as Prometheus labels. Prometheus retention is seven days. Restrict dashboard accounts and monitor disk and memory separately.

CI runs on pushes, pull requests and manual dispatch. The Windows job validates Python using the lock. The Linux job compiles React and builds and imports the image. Docker builds use a CPU-specific Torch wheel. No image is automatically published or deployed. For rollback retain the previous image and the matching offline volume set. The migration runner rejects schema versions newer than the code.
