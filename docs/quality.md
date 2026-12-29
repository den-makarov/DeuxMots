# Engineering checks and self-review

Use the [agent guides](../AGENTS.md) and [security procedure](../SECURITY.md).
Start with a focused regression case. Record pre-existing failures separately.
Use a clean checkout for sample checks if local generated files must survive.

## Select checks by changed behavior

| Surface | Local verification |
| --- | --- |
| All changes | Inspect staged, unstaged and new files. Run `git diff --check` and `git diff --cached --check`. For docs, resolve links and compare instructions with the actual entry points |
| Browser, tools or packaging | Install locked dependencies with `npm ci` in a fresh checkout. Run `make check DICTIONARY_DIR=data/samples` for build, Node and Python tests, lint and package smoke test |
| Practice UI | Serve with `make start`, then `make stop`. Check narrow and wide layouts, focus, keyboard, reveal, next and group changes. Exercise API mode too for shared changes |
| Go API and shared catalog | Run `make server-check` for formatting, vet, race tests, Python parity and account installation checks. Also run sample checks for shared formats |
| HTTPS proxy | Run `make proxy-check` for formatting, vet and race tests. For installation changes inspect the disposable Linux systemd job in CI |
| Dependencies and automation | Follow the [security procedure](../SECURITY.md). Compare commands and tool versions against [push CI](../.github/workflows/ci.yml) |

## Self-review

1. Read the diff as a caller. Trace one normal case and one counterexample
   across every changed interface. Check compatibility with existing cards,
   releases, static practice and optional accounts where relevant.
2. Inspect failure behavior. Look for stale UI, partial writes, unexpected
   requests, sensitive diagnostics and generated files entering the diff.
   Check that tests would detect the defect and still exercise the real path.
3. Fix findings, rerun affected checks and reassess risk. Summarize results
   with the [PR prompts](../.github/pull_request_template.md). Identify
   untested configurations and pending review. Separate local results from
   hosted checks, deployment and publication.
