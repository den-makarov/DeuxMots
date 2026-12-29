# GitHub automation

Follow the [root guide](../AGENTS.md) and [security assessment](../SECURITY.md).

- Keep public checks reproducible from a clean checkout using sample data,
  read-only repository access and checkout without persisted credentials.
  Keep deployment credentials and private artifacts out of test jobs.
- Review action sources, permissions, triggers, caches and uploaded files.
  Treat event fields as input. Pass values through quoted environment
  variables instead of interpolating event text into shell code.
- Match local commands to [CI](workflows/ci.yml). For gate changes demonstrate
  that a failed check fails its job. Verify hosted results for the intended
  revision when available. Distinguish skipped or cancelled jobs from passes.
