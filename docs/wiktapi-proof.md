# Local proof and remaining gates — 2026-12-15

The running installation was not changed. Only public samples were migrated; no private input
was opened. Repository status was clean before implementation.

## Pinned upstream verification

Inspected the actual checkout at `886100d7fbddb1af4e50f5df414ed04f6522c7e7`:

- Database schema version is 4; entries retain edition, word language, POS, senses, sounds,
  translations and forms. The full-word route returns only the last four JSON arrays and omits
  entry-level POS/language, contrary to its raw-entry description. Acceptance needs a source
  sidecar; no headword-only or first-sense promotion is implemented.
- `node scripts/download_kaikki.ts --editions en,fr` is the source-defined selected-edition
  downloader. It was inspected, not run. The importer consumes/deletes its JSONL inputs, so
  preserve original source files/checksums outside its working directory.
- A staging directory containing ONLY en/fr JSONL files can be imported in one operation with
  `node scripts/import_data.ts --fresh --output data/staging.db`. Do not use the all-editions
  wrappers or repeat `--fresh` separately for each edition.
- Upstream Compose references a missing `runtime` target. `prepare_wiktapi.py` validates the
  exact clean checkout, pins both Node base images, names the runtime stage, and replaces the
  `vp` build invocation with `pnpm --dir packages/api exec nitro build`. The unmodified build
  succeeded but `vp` performed another dependency resolution; the corrected build did not.

Both the upstream build target and corrected build target succeeded on Linux arm64 under local
Docker. The corrected image identity and base digests are in `config/wiktapi.lock.json`.
The final slim runtime image has NOT been built/verified; its base is pinned for later work.

Reproduce the tested build and synthetic proof (explicit network only in checkout/build):

```sh
git clone https://github.com/TheAlexLichter/wiktapi.dev.git data/local/wiktapi
git -C data/local/wiktapi checkout 886100d7fbddb1af4e50f5df414ed04f6522c7e7
python3 scripts/prepare_wiktapi.py --checkout data/local/wiktapi
docker build --target build -f data/local/WiktApi.Dockerfile -t deuxmots-wiktapi-pinned:886100d data/local/wiktapi
docker run --rm -i --network none --entrypoint python3 deuxmots-wiktapi-pinned:886100d - < scripts/wiktapi_smoke.py
```

The smoke container is temporary, network-disabled and uses two clearly synthetic entries.
It imports both editions in one independent staging database, starts the actual built service,
queries both word routes and the editions route, verifies the missing POS metadata and verifies
404 for an absent word. No source fixture becomes learner content.

| Local measurement | Result |
| --- | --- |
| Docker allocation | 2 CPUs, 2,053,652,480 bytes RAM |
| Host available disk before proof | approximately 302 GiB |
| Synthetic import | 2 rows, one in each edition |
| Corrected-image import duration | 0.167 seconds |
| Import child-process peak RSS | 127,460 KiB |
| SQLite database bytes | 61,440 |
| Single warm English / French request | 1.863 / 1.063 ms |

These tiny-fixture figures do not estimate full-edition disk, memory, import time or production
latency. These measurements describe the earlier synthetic proof. The real local import is recorded below;
target-hardware verification is still required before milestone 1 can be marked complete. No target server,
production release retention policy or deployment authorization was supplied.

## Local application verification

- Sample inventory: 10 English + 10 French rows; all 20 remain playable as `retained_legacy`,
  all remain linguistically `unreviewed`; six ordered groups. No reference, card value or
  membership changed. Full raw source preservation is checked independently of learner payload.
- Accepted upstream fields: zero in every category. Actual upstream field coverage is unmeasured.
  The synthetic proof and raw lookup tests are not enrichment coverage. Numerical enrichment
  targets remain unset until a real snapshot is measured.
- Automated checks: 16 JavaScript and 14 Python tests; lint; standard extracted-package HTTP
  smoke. New tests cover incomplete/duplicate inventory in both languages, placeholder retention,
  input drift/conflict rejection, explicit cutover/editing, stale revision checks, source fingerprints,
  deterministic releases, API errors/isolation, malformed payloads, response races, release mismatch,
  bounded retries, details concealment, audio failure/stop, resumable lookups and extracted rollback
  serving selected audio. Audio fixtures test packaging/failure handling, not real recording quality.
- Browser: English default, keyboard reveal, French groups, reveal reset, 390px layout, no initial
  console errors. Stopping the test API hid stale cards and offered retry; restarting restored the
  same pinned session release even after a new current release was published. That exercise exposed
  a stale caption/expanded-state issue, which was corrected and covered by regression assertions.
- Static API rollback is emitted from the same immutable payload, including accepted fixture
  details, attribution and local media; no WiktApi or database is required to run it.

Open gates: target-hardware resource measurement; real source/field/dialect/licence review;
real sample enrichment targets; final runtime image; target Linux/LAN/mobile playback acceptance;
consistent-backup restoration and paired code/content rollback on that target. CLI cutover is
implemented/tested but has NOT been applied to the sample collection or any private collection.
The new API profile is intentionally opt-in and has no production installer yet.

## Real local dictionary — 2026-12-16

Both complete Kaikki archives were downloaded, gzip/JSON validated and SHA-256 recorded.
English and French word-language entries from both editions were imported using the pinned
upstream importer: **4,209,985 entries, zero skipped rows**, exact per-edition/language parity,
SQLite integrity `ok`. Other word languages remain in the original archives, outside the query
index. The full original archives remain ignored under `data/local/lexicon/downloads/`.

| Edition | Word language | Entries | Distinct word strings within this pair |
| --- | --- | ---: | ---: |
| English | English | 1,499,161 | 1,396,111 |
| English | French | 404,127 | 391,323 |
| French | English | 194,304 | 179,742 |
| French | French | 2,112,393 | 2,035,520 |

Counts include inflections and overlapping editions, not distinct lemmas. Source fields contain
5,138,455 senses and 1,540,211 examples; 655,601 entries have examples, 2,117,526 have IPA,
531,464 have audio references, 2,432,747 have forms, and 354,390 have translations. These are
raw availability counts, not reviewed enrichment or learner coverage. No recordings downloaded.

Import plus integrity/count checks took 351.151 seconds; peak importer child RSS was 954.55 MiB;
database size 4,990,943,232 bytes. Source validation took 141.10 seconds (English edition) and
46.26 seconds (French edition), with peak RSS 70.92/31.03 MiB. The earlier real-data pilot imported
20,000 rows in 12.01 seconds using 597.7 MiB before authorizing the larger import. Host free disk
remained above 280 GiB; exact peak disk use was not sampled. Docker allocation remained 2 CPUs
and 2,053,652,480 bytes RAM. These are local macOS/Docker measurements, not target-server checks.

The pinned build image serves the completed database read-only on `127.0.0.1:3001`. Seven real
lookups passed across both editions, languages and a phrase, including `book`, `reliable`,
`look after`, `bonjour` and `maison`; an absent word returned 404. Observed request times were
1.80–33.71 ms, a small smoke sample rather than a latency benchmark. Direct SQLite lookup also
verified retained POS metadata. Full runtime/slim-image and target deployment gates remain open.

Reproduction and service controls: [local dictionary workflow](lexicon-reference.md). Local
machine-readable evidence: `data/local/lexicon/{en,fr}-source-report.json`, `snapshot.json`,
`staging/import-report.json`, `api-report.json`, and `sample-lookups.log`. Default offline
`make check` passed (16 JavaScript and 16 Python tests, lint, package smoke); the additional
truncated-gzip preservation test also passed, bringing Python coverage to 17 tests.

Public samples: 30/30 edition lookups found entries; 29 include examples, 30 IPA, 30 audio
references, 30 forms, and 20 translations. These presence checks do not establish alignment.
Accepted enrichment remains zero; the sample parity audit still passes with all 20 cards and
six groups unchanged. Full Python suite: all 17 tests passed with localhost sockets enabled.
