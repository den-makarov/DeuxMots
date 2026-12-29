# Opt-in dictionary migration workflow

See the [project roadmap](../ROADMAP.md) for current migration priorities and release criteria.

The opt-in API and static rollback use the same immutable release. Ordinary commands use
public samples. The [local dictionary](lexicon-reference.md) is a separate source for review.
Private inputs, review decisions, reports and releases stay in ignored storage. Local verification
does not cover target installation, remote playback or deployment recovery.

## Bootstrap, parity and local API

From the repository root, with Python 3.9+:

```sh
make dictionary-import
make dictionary-diff
make dictionary-audit
make dictionary-publish
make api-start PORT=8001
```

Visit http://127.0.0.1:8001. This foreground server does not install or restart any service.
Ctrl+C stops it. Ordinary `make start`, `make build` and `make package` still use the static
CSV builder. Tests require no network or full lexical database; HTTP tests use loopback sockets.

The curated SQLite file is `data/local/curated.sqlite`; immutable releases are under
`data/local/releases`. Both are ignored and survive `make clean`. Every original CSV byte,
header, raw cell, row ordinal and checksum is retained. Incomplete rows and duplicates in
both languages retain their displayed reference, outcome and duplicate target. The compound
internal identity is `(collection, language-prefixed reference)`; group identity is likewise
scoped by collection. Publication uses the exact legacy builder payload before accepted edits.

For another collection, explicitly supply BOTH identity and input selection:

```sh
make dictionary-import COLLECTION=my_collection DICTIONARY_DIR=/absolute/selected/csv-folder
make dictionary-diff COLLECTION=my_collection DICTIONARY_DIR=/absolute/selected/csv-folder
make dictionary-publish COLLECTION=my_collection DICTIONARY_DIR=/absolute/selected/csv-folder RELEASES=data/local/my_collection-releases
```

Never use the `samples` identity for other inputs. Keep separate release roots per collection;
the API serves only the current collection and rejects releases belonging to another one.
`CURATED_DB` selects a separate curated database if desired. The new migration commands use the
two standard filenames in `DICTIONARY_DIR`; independent `ENGLISH_CSV`/`FRENCH_CSV` overrides
continue to apply only to the legacy builder.

## Final synchronization and cutover

Before cutover, CSVs remain authoritative. `dictionary-diff` reports input checksum changes,
added/removed/changed/reordered references and learner-payload equality. `dictionary-sync`
updates staging only explicitly; it refuses changed CSVs when any accepted field selection
exists. Export both revisions, reconcile CSV and accepted decisions, and re-review against
the resulting revision. No automatic conflict winner is chosen. Export is lossless bootstrap
CSV plus original inventory, current working payload, current selections and editorial log:

```sh
python3 scripts/dictionary.py export --file data/local/export-before-cutover
```

Use a SQLite-consistent backup for full recovery, including lookup evidence and decision history:

```sh
python3 - <<'PY'
import sqlite3
with sqlite3.connect('data/local/curated.sqlite') as source:
    with sqlite3.connect('data/local/curated-backup.sqlite') as backup:
        source.backup(backup)
PY
```

Do not cut over a real collection until the staged acceptance gates are met. Freeze CSV edits,
synchronize, inspect the diff, publish and verify parity. Then create an ignored JSON decision:

```json
{
  "expectedRevision": "COPY_REVISION_FROM_DICTIONARY_AUDIT",
  "decision": "accepted",
  "reviewer": "ACTUAL_REVIEWER",
  "date": "ACTUAL_REVIEW_DATE",
  "reason": "ACTUAL_PARITY_AND_CUTOVER_APPROVAL"
}
```

```sh
python3 scripts/dictionary.py cutover --file data/local/cutover.json
```

Cutover rechecks both input checksums and complete payload parity in the same operation, records
the decision and makes the database authoritative. Import/sync then fail; publication no longer
reads CSVs. No real/sample cutover was performed as part of implementation.

After cutover, the same decision envelope and a fresh `expectedRevision` are required for:

| Command | Additional JSON fields | Effect |
| --- | --- | --- |
| `card-add` | `value`: complete card object, unused `en:N`/`fr:N`, existing `groupId` | Append an explicitly accepted card; suppressed source IDs remain reserved |
| `card-correct` | `card`, `values`: supported text fields | Correct current content without changing its reference |
| `group-rename` | `group`, `title` | Rename while retaining stable group ID and position |
| `membership-move` | `card`, `group` | Move to an existing same-language group; preserve card identity and global card ordering |
| `unselect` | `card`, `field` | Withdraw an accepted selection before realigning/correcting a card; keep history |

Run, for example, `python3 scripts/dictionary.py group-rename --file data/local/rename.json`.
Pass `--collection` and `--db` consistently for other collections. Corrections to cards with
selected enrichment are blocked until selections are explicitly withdrawn/reconciled.
Every edit returns its new revision; stale concurrent edits fail. Source inventory is never
rewritten by these commands. `export` retains original CSVs separately from `working.json`;
post-cutover edits are in the latter, not silently presented as an unchanged CSV export.

## Local merge and release verification

Run from the repository root with the selected collection's two CSV files. Use separate ignored
directories for each collection. The example below selects the previous private collection.
Default builds still use samples. The merge uses the pinned local SQLite snapshot without sending
prompts externally. The snapshot manifest identifies the source dumps. Keep it paired with the
corresponding verified database.

```sh
stage=data/local/private-migration
mkdir -p "$stage"
python3 scripts/dictionary.py import --collection private --data-dir data/private --db "$stage/curated.sqlite"
python3 scripts/merge_dictionary.py prepare --collection private --db "$stage/curated.sqlite" --output "$stage/review.json"
run_id=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["run"])' "$stage/review.json")
python3 scripts/merge_dictionary.py report --collection private --db "$stage/curated.sqlite" --run "$run_id" --output "$stage/outcomes.json"
```

Preparation checkpoints each source row, including aliases. It searches both editions for the
prompt, case and apostrophe variants, and the noun following a French elided article. Scores
only order suggestions. A lookup may yield unrelated senses. Check the learner's meaning, POS,
form, equivalent and usage before selecting a candidate. An elided noun cannot supply whole-form
audio or IPA. The optional `retain` command takes the same run, collection and database arguments
plus `--reviewer`, `--date` and `--reason`. It records existing values and unresolved fields
without certifying language quality. Run it before reporting field outcomes.

With `card_ref` set to the displayed reference in lowercase and `sense_id` set to a candidate's
`id` from the inspection file, create a pending decision in ignored storage.

```sh
python3 scripts/merge_dictionary.py inspect --collection private --db "$stage/curated.sqlite" --run "$run_id" --card "$card_ref" --output "$stage/card.json"
python3 scripts/merge_dictionary.py draft --collection private --db "$stage/curated.sqlite" --run "$run_id" --card "$card_ref" --candidate "$sense_id" --field details --output "$stage/draft.json"
```

Fill in the review fields described below. Keep the candidate evidence, previous value and run
unchanged. Use `original` for the source value. For additional material use `field=details` and
`detailKind` of `grammar`, `meaning`, `example` or `translation`, with the appropriate `language`.
Examples must occur in the selected sense. Include the exact target-language `translation`
object for an equivalent and explain its sense alignment. For IPA or audio include the actual
`sound` object and dialect. Check recording rights separately. Audio downloads are never implicit.

Pass a completed decision or a JSON array of decisions to `accept`. A failing batch rolls back
in full. Replaying identical decisions has no effect. To supersede a selection provide its
`supersedes` SHA-256 from the previous complete stored decision serialized with `dictionary.encoded`.
One selection per field per card is supported. Keep older signed-off decisions for recovery.

```sh
python3 scripts/dictionary.py accept --collection private --db "$stage/curated.sqlite" --file "$stage/accepted.json"
python3 scripts/dictionary.py publish --collection private --data-dir data/private --db "$stage/curated.sqlite" --releases "$stage/releases"
make api-start PORT=8001 RELEASES="$stage/releases"
```

In another terminal, check the running preview before cutover. This compares the full raw CSV
inventory, ordered group responses, recorded field changes and static archive. Restart the
preview after republishing to refresh bundled notices and assets.

```sh
python3 scripts/check_dictionary_release.py --collection private --data-dir data/private --db data/local/private-migration/curated.sqlite --releases data/local/private-migration/releases --port 8001
```

## Reference lookups and explicit field acceptance

Use the pinned self-hosted service only after its proof gate. Supply a snapshot JSON containing
`codeRevision` from `config/wiktapi.lock.json`, `schemaVersion: 4`, and `dumps.en`/`dumps.fr`, each
with real `source` and `sha256`. No downloads occur implicitly.

```sh
python3 scripts/wiktapi_enrich.py --base-url http://127.0.0.1:3000 --snapshot data/local/snapshot.json
```

This queries all selected source rows (English edition for English; English and French editions
for French), saves raw evidence and response fingerprints, and checkpoints each request in
SQLite. Each request has a 10-second timeout, 4 MiB limit and at most three attempts. Re-running
resumes failed requests; found/missing/invalid outcomes remain tied to their snapshot. Invalid
schema is a review issue, not a retryable missing word. No proposal is automatically accepted.
The pinned word endpoint omits entry POS and word language: attach the corresponding raw
source-extract entry as an evidence sidecar before reviewing sense/form alignment.

```sh
python3 scripts/dictionary.py accept --file data/local/accepted-field.json
make dictionary-audit
make dictionary-publish
```

An acceptance JSON requires `card`, `field`, nonempty text `value`, `baselineRevision` from audit,
`decision: accepted`, `reuse: accepted`, `reviewer`, `date`, `reason`, `alignmentReason`, `edition`,
`partOfSpeech`, exact displayed `wordForm`, `scope` (`primary` or `alternative`), HTTPS `source`,
`original`, `license`, and `attribution`. `evidence` contains the raw `entry`, selected `sense`
(which must occur in `entry.senses`) and `snapshot`. Top-level `entry`, `sense`, `snapshot` are
SHA-256 of those JSON objects serialized by `dictionary.encoded` (sorted keys, UTF-8, compact
separators). Entry POS/language must agree with the decision and card. Fingerprints preserve
snapshot identity, not a claim that array positions are stable across updates.

Supported selections: `meaning`, `equivalent`, `example`, `ipa`, `explanationFr`, `details`,
`audio`. Grammar belongs in labelled details. Alternative senses are allowed only as labelled
details. Each field is one selected item per card in this first schema. Reaccepting a field
replaces its selection and appends to history. Audio `value` is a local Ogg/MP3 path, with
`sha256`, `creator`, `dialect` and asset-level attribution/licence; bounded file signatures and
checksum are checked. Review actual decoding, dialect and licence before accepting. The file
is copied into the release; learner requests never fetch remote audio or WiktApi.

## Immutable releases, API and rollback

Publisher derives the release ID from collection, baseline/editorial revision, selected values,
evidence and application asset hashes. It writes staging output, checksum-verifies it, renames
atomically, then replaces `current`. It retains all existing releases; no automatic expiry.
Keep active and previous releases indefinitely. An operator may archive older release directories
only after session/support policy permits expiry; those requests return 410. Never edit a
published release or point `current` at an unverified directory. Restart the opt-in process when
changing application code; its static assets are fixed at startup, while catalogs follow current.

Publishing compares card IDs with the current release. It stops when an ID disappears or its
prompt changes, because personal groups and statistics will refer to these IDs. New cards and
other edits pass. After reviewing an intended change, name each ID, for example
`make build-enriched ACCEPT_CARDS="en:12 fr:7"`. A failed check leaves the current release active.

Every release contains `release.json`, `manifest.json`, `static/`, and a deterministic `static.tar`
containing only a usable `deuxmots/` app. API and static data come from the same selected payload.
Attribution, accepted details and selected media are included. No raw CSV/database/review records
are served. Full source evidence remains in the curated database and must be backed up separately.

To run static rollback without the API, database, source CSVs or WiktApi:

```sh
release=$(cat data/local/releases/current)
mkdir -p dist/rollback
tar -xf "data/local/releases/$release/static.tar" -C dist/rollback
HOST=127.0.0.1 PORT=8002 sh dist/rollback/deuxmots/run.sh
```

Use an empty extraction destination for each rollback. For content rollback, validate the prior
release with `dictionary.verify_release`, atomically replace `current` with that release ID, and
restart the API process if its code/assets differ. No deployment command is automatic.

Version 1 JSON uses `schemaVersion`, `collection`, `release`. Catalog exposes ordered `groups`,
`frenchGroups`, `coverage`; groups have `id`, `title`, `total`, `available`, `incomplete`, `duplicates`.
`GET /api/v1/groups/{id}/cards?release={sha256}` returns `groupId`, `cards` in original order.
Cards retain legacy IDs/fields and optional `details`/`audio`. Details items contain `kind`,
`scope`, `text`, `source`, `attribution`, `license`, `partOfSpeech`, `wordForm`.
`GET /api/v1/cards/{id}/details?release=...` returns `cardId`, `details`.
`GET /media/{sha256}.ogg?release=...` (or `.mp3`) serves only selected local audio.
`GET /healthz` is a non-content process readiness endpoint.

Errors: `{ "error": { "code": "...", "message": "..." } }`. Missing/invalid release: 400;
unknown resource: 404; unavailable/wrong-collection release: 410; invalid active release: 503.
GET and HEAD share headers/status. The client retries transport/5xx once with an 8-second timeout,
caches groups within its pinned release, and rejects inconsistent responses. Failed loads hide
old cards and offer retry. Expiry requires reload. Static rollback is explicit; an outage never
silently substitutes samples. The Python server is for trusted LAN testing, not public hosting.

## Backup and recovery

The updater restores the previous installation by itself when a new one does not start. This was
tested on the LAN server on 2026-12-28 with a deliberately broken package. For other problems, keep a
backup outside the application folder before each update. On the server:

```sh
umask 077
backup=~/deuxmots-backups/$(date +%Y%m%d-%H%M%S)
mkdir -p "$backup"
tar -C ~ -czpf "$backup/deuxmots-api.tar.gz" deuxmots-api
cp -p ~/.config/systemd/user/deuxmots-api.service "$backup/"
```

Copy that folder to another computer. It contains private vocabulary. To recover, set `backup` to
the chosen folder:

```sh
systemctl --user stop deuxmots-api
mv ~/deuxmots-api ~/deuxmots-api.failed
tar -C ~ -xzpf "$backup/deuxmots-api.tar.gz"
cp -p "$backup/deuxmots-api.service" ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now deuxmots-api
```

Check the catalog and practice before deleting `~/deuxmots-api.failed`. The application folder holds no
personal data. With accounts on, an older application may refuse a database that a newer one upgraded. Then
also [restore the user backup](#restore-accounts-and-reconcile-access) made before that update.

## Accounts on the server (in development)

Accounts need the [HTTPS proxy and Google sign-in](https-setup.md) first. With accounts on, the app accepts
connections only from the server itself.

Personal data and settings stay outside the application folder:

| File on the server | Content |
| --- | --- |
| `~/.config/deuxmots/env` | `DEUXMOTS_BASE_URL`, `DEUXMOTS_GOOGLE_CLIENT_ID` and `DEUXMOTS_GOOGLE_CLIENT_SECRET`, one `NAME=value` per line without quotes |
| `~/.config/deuxmots/demo-groups.txt` | Group IDs that guests may practice |
| `~/.local/share/deuxmots/users.sqlite` | Accounts and personal data |
| `~/.local/share/deuxmots/backups/` | Daily copies, deleted after 30 days |

Both settings files need `chmod 600`. Turn accounts on or off with a normal update. Later updates keep
the choice:

```sh
make deploy-enriched TARGET=user@server PORT=8000 ACCOUNTS=on
```

The updater checks the settings before it stops anything. It saves a copy of the user database, starts
the new version and checks that a guest is refused a locked group. If anything fails, it returns the
previous application, and the saved data if the new version had upgraded the database.
`ACCOUNTS=off` opens the full collection to everyone who can reach the server, also through the HTTPS
proxy. It keeps the user data and the daily backup, which deletes old copies.

If the server loses power or the update is killed, run the same deploy command again. It first returns the
previous version, or keeps the new one if that was already installed, because people may have used it. Until then `~/.deuxmots-previous` holds the
previous application and `~/.deuxmots-update.json` the record needed to return it. Do not delete them.

A systemd timer saves a checked copy every day. Keep the newest one on another computer as well. This
saves it as `data/local/backups/users-latest.sqlite`, replacing the previous copy:

```sh
make fetch-user-backup TARGET=user@server
```

This copy does not expire by itself. Fetch a new one or delete it at least every 30 days, so it does not keep
the data of deleted people.

### Restore accounts and reconcile access

Use this checklist for a manual restore. The operator must confirm current access
before restarting. Restoring clears sessions but also returns account and
invitation permissions to their state at backup time.

1. Identify the backup time and obtain a trusted, private record of subsequent
   access decisions. If the current database is readable, compare its
   `list-users` output before replacement. Keep addresses and IDs out of Git,
   tickets and shared logs. Set `copy` to the chosen backup path.
2. Verify the copy, stop the service and restore. Stop on any error. The
   restore command retains the replaced database for 30 days and prints its location.
   If it cannot save the current data, for example on a full disk, it changes nothing.

```sh
account_admin() {
  ~/deuxmots-api/deuxmots-server admin --db ~/.local/share/deuxmots/users.sqlite "$@"
}
account_admin verify-backup "$copy" &&
  systemctl --user stop deuxmots-api &&
  account_admin restore "$copy" &&
  account_admin list-users
```

3. Keep the service stopped. Compare every active account and pending invitation
   with current approvals. Use `account_admin disable-user ID` for suspended
   accounts and `account_admin revoke-invite EMAIL` for withdrawn invitations.
   If the backup predates registration, a subsequently removed user may appear
   as a pending invitation. Revoke it too. For confirmed deletions, verify the
   restored ID against the decision before running `account_admin delete-user ID`.
4. Run `account_admin list-users` again and `account_admin stats`. Confirm
   the approved users, pending invitations and zero signed-in users. Leave
   the service stopped if the record is incomplete or any discrepancy remains.
5. Only after reconciliation, run `systemctl --user start deuxmots-api`.
   Confirm guest restrictions and fresh sign-in for an approved test account.
   Stop the service again if checks fail. Record the date, operator and outcome
   privately. Apply this checklist again if restoring the retained copy.

## Single-directory Linux updates

For a trusted 64-bit Intel or AMD Linux server with SSH, systemd user services and Python 3.9+ at
`/usr/bin/python3`. Python runs only the updater. The application is one compiled Go program.
With Go installed on the publishing computer, run this from the repository root on the publishing computer.
Replace the SSH destination with your server account.

```sh
make build-private
make deploy TARGET=user@server
```

`make build-private` runs the sample checks, publishes from the existing private curated
database and builds `deuxmots-api.pyz` beside the releases directory. Run it again after edits.
Only deploy after a successful build. The deploy target requires an explicit SSH destination
on the command line and checks that the package matches the current private release before
transfer. No destination is saved. The lower-level `scripts/package_api.py` still defaults
to samples and supports building and deploying in a single invocation with `--target`.

The updater sends a temporary installer over SSH. It checks that the new server runs on the
target and accepts the release before stopping anything. It then switches the user
service to `~/deuxmots-api`, and checks the catalog on the configured HTTP port. New installs
use 8001. The updater preserves a custom `--port` in an otherwise unchanged service file
and stops before modifying an unrecognized unit. If startup or the
catalog check fails, it restores the previous installation. After success it removes the
temporary backup. Keep original versioned archives on the publishing computer during migration.
The updater uses them to recognize unchanged versioned installations and archives in the
server account's home directory for cleanup. Modified installations are preserved.
For a new server, enable lingering once with `sudo loginctl enable-linger "$USER"` so
the user service runs after logout. Existing lingering settings persist across updates.

Installations up to v0.2 ran a Python server. The updater replaces that service, keeps its port
and returns to it if the switch fails. An older Python package cannot be installed over the Go
service. To go back afterwards, use the [backup](#backup-and-recovery).

The server keeps only the current API release, including selected media. The full release
history and static rollback archives remain on the publishing computer. Sessions pinned to
a replaced release receive HTTP 410 and must reload. Use `systemctl --user status deuxmots-api`
and `curl -f http://127.0.0.1:8001/api/v1/catalog` on the server to check the running release,
substituting your configured port for 8001.
