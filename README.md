# DeuxMots

See the [project roadmap](ROADMAP.md) for current priorities, vocabulary review progress and proposed releases.

An opt-in [API dictionary staging workflow](docs/dictionary-workflow.md) now preserves existing cards in immutable API/static releases. The [WiktApi migration plan](docs/wiktapi-migration-plan.md) tracks remaining self-hosting, enrichment and deployment gates. The static setup below remains the default.

The separate [local Wiktionary reference dictionary](docs/lexicon-reference.md) provides real English/French entries, senses, examples and pronunciation metadata from Kaikki dumps. The [private merge workflow](docs/dictionary-workflow.md#local-merge-and-release-verification) explains how to review candidates, publish and verify the API and rollback. Download/import and lookup commands are explicit; reference entries never automatically replace learning cards.

DeuxMots is a static vocabulary practice app with English unit groups and beginner French topic groups. Reveal an English meaning, French analogue, and English example in English mode; reveal the English translation and available supporting content in French mode.

## Version and license

Open **About us** in the footer for the build version, source link and license.
Builds combine [VERSION](VERSION) with the first seven characters of the Git commit.
Source copies without Git or an archive commit use `local` in place of the hash.
The application version is separate from the immutable dictionary release ID.
Development uses a suffix such as `0.2-dev`. A release uses `0.2` and tag `v0.2`, then development resumes at `0.3-dev`.

### Contributing

Start with the [agent and architecture guide](AGENTS.md). Select the
[engineering checks](docs/quality.md) for the affected areas and complete
the [security assessment](SECURITY.md) before handoff.

### Codex workflows

- [Create new release](.agents/skills/deuxmots-release/SKILL.md) runs the release checks, publishes the GitHub release and opens the next development cycle.
- [Let's implement new feature](.agents/skills/deuxmots-feature/SKILL.md) starts a branch for the requested change, tests and verifies it on old-lenovo, then opens a pull request and merges after CI passes.

The original application code is available under the [MIT License](LICENSE).
See [third-party notices](THIRD_PARTY_NOTICES.md) for dictionary and media terms.

## Try it locally

Python 3.9+ builds the dictionary data and runs the local server:

```sh
make start
```

Open http://127.0.0.1:8000 and use `make stop` when finished. `make start` automatically builds the data module. Run `make build` again after editing CSVs, then reload the browser. Use a web server rather than opening the HTML file directly.

`make tests` requires Python 3.9+, Node.js, and npm. For linting use Node.js 20.19+, 22.13+, or 24+, run `npm ci` once, then `make lint`.

GitHub Actions runs `npm audit --include=dev --audit-level=high`, `npm ci` and `make lint check` on every push to any branch or tag. CI uses a GitHub-hosted Ubuntu runner with Node.js 24, Python 3.12 and the public dictionaries in `data/samples`. The build and package stay on the temporary runner. CI uploads no artifacts.

## Learning modes and dictionary data

- English is the default. Choose a unit group; only groups with complete cards are available. Reveal the meaning, French analogue, and English example. An Oxford search link appears for single English words, not for phrases, collocations or phrasal verbs.
- French offers broad topic groups; choose a group before practicing. Reveal the English translation, example and useful explanations where supplied. Public samples include IPA pronunciation in both languages. French cards link to Larousse, using an explicit entry URL when supplied or a word lookup otherwise.
- With more than ten playable groups, choose a range of up to ten by its numbers and first topic. Changing ranges selects the first group in the range. Changing language, level or type returns to the first range.
- Changing language or group resets the deck and hides the answer. Cards do not repeat within a cycle. Reloading clears session state.
- The editable dictionaries are `data/samples/english-terms.csv` and `data/samples/french-candidates.csv`. They are small original examples for development and demonstration.
- Default builds include ten English words in three groups (four, three, and three) and ten French words across three small topic groups. Full personal collections belong under the ignored `data/private/` directory and are selected explicitly. CSV rows and IDs are preserved.

`make build` validates the CSVs, prints coverage, and generates `src/dictionaries.generated.js`, which is ignored by Git. CSV headers and language-scoped numeric IDs must be valid and unique. Optional `ipa` columns can supply reviewed pronunciations; an optional French `dictionaryUrl` column accepts reviewed HTTPS Larousse French-entry links and overrides the default word lookup. It keeps incomplete records in the CSVs while excluding them from practice and removes formulaic explanation placeholders from the generated French deck. See the [application design](docs/application-design.md) and [dictionary design](docs/dictionary-design.md).

The data is bundled locally, so practice does not need an external API. Dictionary websites require internet access. There are no accounts, database, persistent learning history, or offline installation. Alternative collections should be reviewed for language accuracy before use.

## Resumable draft verification

Use one or more local Codex sessions in the same checkout with the private data present.
Start or resume each assignment by repeating its prompt in a fresh session after the previous one stops.

| Assignment | Prompt |
|---|---|
| Elementary | Use $deuxmots-verify as elementary-1 for level elementary. Continue until exhausted or the session limit approaches. |
| Upper-intermediate | Use $deuxmots-verify as upper-1 for level upper-intermediate. Continue until exhausted or the session limit approaches. |
| Advanced | Use $deuxmots-verify as advanced-1 for level advanced. Continue until exhausted or the session limit approaches. |
| Source check | Use $deuxmots-source-check as elementary-check-1 for level elementary. Continue until exhausted or the session limit approaches. |
| Handoff | Use $deuxmots-review-status to report progress, open claims and remaining issues. |

The [verification skill](.agents/skills/deuxmots-verify/SKILL.md) checks every contextual
draft and all its alternative meanings offline. Use distinct worker names for concurrent
sessions. A worker resumes its unfinished record, and other workers may reclaim it after
30 minutes. Completed records survive restarts. A new session must be started manually.

The [source-check skill](.agents/skills/deuxmots-source-check/SKILL.md) is the second pass.
It compares reviewed records with Wiktionary, FreeDict and Tatoeba. Doubtful cases keep the
recommended value and an open question under the label `AI-suggested, needs confirmation`.
`python3 scripts/crosscheck.py fetch` downloads the public datasets once to the ignored `data/local/lexicon/crosscheck.db`. Lookups then run offline, so private
vocabulary is never sent to a website. First-review decisions are kept unchanged.

Run `python3 scripts/verify_drafts.py init` once or to confirm the existing queue.
Use `python3 scripts/verify_drafts.py status` or the
[progress skill](.agents/skills/deuxmots-review-status/SKILL.md) for counts.
The ignored database at `data/private/level-enrichment/verification/progress.sqlite`
holds the private draft snapshot and per-record decisions. Preserve it across sessions.
Back it up privately with SQLite's backup API before changing source files. Input changes
stop the queue to prevent stale decisions. Proposed corrections and unresolved findings
remain separate from accepted vocabulary and require editorial review.

## Local review batches

Run `make review PORT=8002` and open http://127.0.0.1:8002/ on this computer.
Select Elementary, Upper-intermediate or Advanced, then a group. The deck includes every draft in that group.
Reveal shows the lesson meaning first. Other meanings can include their own part of speech,
French equivalent and example. All additions in this preview are unverified drafts.
Use `make review-verified` to preview the source-checked values instead. Reveal marks each
item that needs confirmation with `*` and explains it at the bottom of the card:
`* AI-suggested, needs confirmation`. A link opens the French in Google Translate, back into
English, for comparison. Only the clicked term is sent. Agreement is a hint, not a source.
The preview is read-only. Stop it with Ctrl+C. Use `make build-review` to build without serving.

This requires a verified current private API release, the three additional level CSVs
in `data/private/`, and matching `level-enrichment/ledger.jsonl` and `local-review.jsonl`.
If present, `level-enrichment/context.jsonl` supplies one contextual draft per source row.
The build checks its level, source ID, term, group and original values against the ledger.
Rebuild after updating those files together. The separate preview under
`data/local/review-preview/releases/` contains private drafts. Keep it local.
Normal sample builds and `make build-private` exclude these batches.

### Enriched private LAN release

To share the three additional levels on a trusted LAN, use the separate enriched build. It uses the
current private base release and the source-checked values, and stops if any check is unfinished.
Items that still need confirmation keep their `*`. The API bundle is stored under
`data/local/private-enriched/`. The private ledger, task files and source database stay local.

```sh
make build-enriched
make deploy-enriched TARGET=user@server PORT=8000
```

Deployment restarts the user service and checks the release ID on the selected HTTP port.
The standard `make deploy` uses the regular private bundle and excludes these levels.

### Go server

The private LAN packages run the Go server in `server/`. It serves the same read-only API as
`scripts/api_server.py`, which remains for local previews and as the reference for comparison.
Building a private package needs the Go version named in `server/go.mod`. The public samples and
the static app do not need Go.

```sh
make server-check                       # format, vet, tests and comparison with the Python API
make dictionary-import dictionary-publish   # sample release for a local run
dist/deuxmots-server --releases data/local/releases --port 8004
```

#### Accounts (in development)

Accounts for v0.4 are off unless the server gets a user database with `--accounts-db`. Guests can
then practice only the groups listed in the file given with `--demo-groups`, one group ID per line
and at most one per language, level and type. Other groups show a lock and need sign-in. Without the
file every group is locked. See [the sample list](data/samples/demo-groups.txt). HTTPS and installation
on a shared server are not ready yet. Try accounts on one computer with sample words and a made-up Google, which offers one invited person and two
who are refused on purpose:

```sh
make dictionary-import dictionary-publish
make accounts-demo
```

The samples have one English level with three groups. To use the private levels instead, list your
demonstration groups in a local file and run:

```sh
make build-enriched
make accounts-demo RELEASES=data/local/private-enriched/releases DEMO_GROUPS=data/local/private-enriched/demo-groups.txt
```

Administration uses the same program. Run it without a command to list all commands:

```sh
dist/deuxmots-server admin --db data/local/accounts-demo/users.sqlite list-users
```

For real Google sign-in set `DEUXMOTS_BASE_URL`, `DEUXMOTS_GOOGLE_CLIENT_ID` and
`DEUXMOTS_GOOGLE_CLIENT_SECRET` in the environment. The callback address is the base URL followed by
`/auth/google/callback`. Keep the secret out of Git. See the [technical design](docs/accounts-technical-design.md).

## Alternative and private dictionaries

For the [imported private API collection](docs/dictionary-workflow.md#single-directory-linux-updates), run:

```sh
make clean
make build-private
make deploy TARGET=user@server
```

Cleaning is optional. It preserves the curated database, releases and last API package.
`build-private` runs the standard sample checks, verifies and publishes the private collection,
then builds `data/local/private-migration/deuxmots-api.pyz`. Stop if the build fails.
`deploy` sends the built package unchanged over SSH. Supply the destination on each invocation.
Rebuild after changes. The static CSV workflow below remains separate.

The public dummy/sample CSVs in `data/samples` are always the default. `make build` uses them even when full dictionaries are present locally. To select a folder containing your full collections:

```sh
make build DICTIONARY_DIR=data/private
make start DICTIONARY_DIR=data/private
make package DICTIONARY_DIR=data/private
```

`DICTIONARY_DIR` can be any local folder containing `english-terms.csv` and `french-candidates.csv`, for example `make build DICTIONARY_DIR="/path/to/full-dictionaries"`. Keep private inputs under `data/private` when storing them inside this repository.

Choose independent files with `ENGLISH_CSV=...` and `FRENCH_CSV=...`, or use the generator's `--data-dir`, `--english-csv` and `--french-csv` options. See [dictionary inputs](data/README.md) for the schemas and examples. The converter accepts normalized CSVs rather than downloading vocabulary automatically.

Private inputs, generated browser data and `dist/` stay ignored by Git. A private-data package includes its selected vocabulary for the people using that deployment. A default `make build`, `make start`, or `make package` returns to samples; private input selection is never automatic.

## Real-user testing

The app is ready to deploy for a small invited trial on a trusted local network, using the currently eligible draft words. See the [readiness review](docs/deployment-readiness.md) for verification and remaining target-server acceptance. Use [the user-testing guide](docs/user-testing.md) for release checks, target-server acceptance, and feedback. Each card shows a stable word reference for reporting corrections. The sample dictionary demonstrates the flows. Trial content and language review depend on the selected inputs; pronunciation and French dictionary links are optional.

Run `npm ci` once for the lint dependencies, then `make check` before deployment. This runs the tests, lint, packaging and an extracted-package HTTP smoke check without installing a service. The target machine still needs the installation and device checks in the guide.

## Hosting

Serve the repository's static files over HTTPS on any static host. The packaged systemd service has been verified serving requests on a local network. No public provider or domain has been selected. Offline caching is not currently included.

## Make commands and distribution

- `make build` validates CSVs and generates the browser dictionary module.
- `make tests` builds the data and runs JavaScript and Python tests.
- `make check` runs tests, lint, packaging and the standalone package smoke check.
- `make lint` checks JavaScript for common errors and basic style rules using ESLint.
- `make start` starts a background development server at `http://127.0.0.1:8000`; `make stop` stops that managed server. Override with `make start HOST=0.0.0.0 PORT=8080` to listen on a different interface or port. The PID and log are in `dist/`.
- `make package` creates `dist/deuxmots.tar.gz` with its own deployment README; `make clean` stops the managed development server and removes `dist/` and the generated dictionary module.

To run the package, extract it and run `./run.sh` from its `deuxmots` directory. It requires Python 3.9+, listens on all interfaces on port 8000 by default, and runs in the foreground; override with, for example, `HOST=127.0.0.1 PORT=8080 ./run.sh`. Press Ctrl+C to stop it.

On a Linux system using systemd and Python 3.9+ at `/usr/bin/python3`, run `sudo ./install.sh` from the extracted directory. It copies the application to `/opt/deuxmots` and registers `deuxmots.service`; it does not start or enable the service. Use `sudo systemctl start deuxmots`, `sudo systemctl stop deuxmots`, and `sudo systemctl status deuxmots` to manage it, or `sudo systemctl enable deuxmots` to start on boot. To change the host or port, use a systemd override (`sudo systemctl edit deuxmots`) with `[Service]` and `Environment=HOST=...` or `Environment=PORT=...`, then restart the service. Re-running the installer updates the files and unit; restart an already running service afterward. The installer replaces the application files and unit at those paths; back up local changes first. For an update, stop the service before installation and keep the previous tarball for rollback. See [the deployment instructions](docs/package-readme.md).

The included Python server serves only application assets, sends no-store headers for test updates, and is intended for a trusted local network and does not provide HTTPS or authentication. Restrict access with the host firewall as appropriate; use a suitable HTTPS web server or reverse proxy for public access.
