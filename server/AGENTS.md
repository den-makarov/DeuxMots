# Go API and accounts

Follow the [root guide](../AGENTS.md) and [accounts design](../docs/accounts-technical-design.md).

- Wire flags, dependencies and routes in `main.go`. Keep release loading,
  guest views and learner handlers in `catalog`. Keep identity, sessions,
  administration and SQLite operations in `account`. Keep fake Google local
  to demos and tests.
- Use gofmt, short package-local helpers and explicit error returns. Pass
  request context to blocking operations. Return safe errors to clients.
  Use parameterized SQL and transactions for related writes.
- Preserve the shared /api/v1 response shapes, status codes and release
  selection. Check authorization on every protected route and release,
  including credits. Never rely on the browser to filter private cards.
- Keep accounts opt-in. Exercise both configurations. Test guest denial,
  authenticated access and revoked sessions where applicable. For schema
  changes test backup and restore on a disposable database.
