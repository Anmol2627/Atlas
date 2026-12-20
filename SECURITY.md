# Atlas security policy

The v1 release candidate is for a single trusted operator on a local machine. No publicly hosted instance or shared tenant isolation is offered. Use the latest reviewed revision.

## Reporting a problem

Use [GitHub private vulnerability reporting](https://github.com/Anmol2627/Atlas/security/advisories/new) if enabled. If unavailable, ask the maintainer for a private reporting channel without posting details. Never include live keys, proprietary files, personal data or complete snapshots. Include the commit, affected interface, expected isolation, observed behavior and a minimal synthetic reproduction. Public disclosure should wait for coordination.

## Operator checklist

- Bind services to loopback. Restrict access to storage, queues, backups, metrics and logs. Do not expose Redis, Neo4j, Qdrant or Postgres to the internet.
- Use independent high-entropy credentials and scoped grants. Rotate leaked keys and invalidate sessions. Treat Docker and Redis access as privileged. Drain old workers before updating the Python package.
- Only run the trusted Atlas application. Treat downloaded Git objects, comments and model output as untrusted data. Never execute indexed code, install its dependencies or let a tool response authorize another action.
- Secret filters are heuristic. Review the source before indexing or sharing it. Leave generation and tracing disabled unless you have approved the destination and content. A valid source span cannot establish that a model's explanation is correct.
- Keep generated credentials outside Git. For recovery and migration see [operations](docs/OPERATIONS.md).
