# HTTPS proxy

Follow the [root guide](../AGENTS.md) and [HTTPS setup](../docs/https-setup.md).

- Keep TLS, certificate storage and upstream forwarding here. Leave user
  identity and catalog policy to the server. Use gofmt and explicit errors.
- Validate host and upstream configuration before serving. Keep the backend
  on loopback. Do not trust client-supplied forwarding headers. Keep DNS
  credentials out of arguments, logs, examples and application packages.
- Review setup.sh, the service unit and env.example together. Test with a
  local authority and fake upstream. Check rejection of unexpected hosts
  and safe failure when the upstream is unavailable. Reserve system-wide
  installation tests for disposable hosts.
