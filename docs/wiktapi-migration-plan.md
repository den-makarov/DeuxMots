# Self-hosted WiktApi migration plan

See the [project roadmap](../ROADMAP.md) for current progress across all six milestones. Static deployment remains the default. Milestone completion requires the evidence below.

## Outcome and scope

> **Scope change, 2026-12-28.** Pronunciation recordings are no longer planned. See the [roadmap](../ROADMAP.md#v03--migration-close-out) for the measured coverage. Audio requirements below describe the existing optional support and are not acceptance criteria. IPA remains in scope.
>
> v0.3 now covers only release checks and recovery tests. Full row-by-row enrichment and target-hardware self-hosting moved to later work. The six steps below remain the reference for that work.

Use self-hosted WiktApi as a rich lexical reference for English and French, with a separate curated DeuxMots database selecting the material used in lessons. Preserve the current language/group selectors, card, reveal/next behaviour, keyboard access, responsive layout and session-only shuffling. Keep English unit groups and beginner French topics deliberately different.

The target is richer content for only the words and phrases in the previous private collection, using the now-imported local reference dictionary. Preserve its exact groups, order and memberships; do not expand the curriculum. Select meanings, examples, translations, grammar and IPA field by field under the [merge policy](dictionary-design.md#private-collection-merge-policy). Importing a lexical entry does not automatically add it to a learning group or make it a reviewed card. Existing learning content, stable references and editorial choices must survive the migration.

This extends the initial static-release architecture. Accounts, learner tracking, progress storage, a general dictionary search product and an editorial web application are outside this migration. Command-line review/import/export tools are sufficient initially.

## Architecture decision

Keep two independent SQLite databases with different ownership:

| Component | Responsibility | Update policy |
| --- | --- | --- |
| WiktApi lexical database | Imported Wiktionary senses, sounds, translations and forms | Replaceable, versioned upstream snapshot; never edit it to curate lessons |
| DeuxMots curated database | Stable cards/groups, reviewed content, selected source senses/assets, overrides, provenance and release records | Application-owned migrations and explicit editorial promotion |
| Enrichment worker/CLI | Query WiktApi, retain evidence, propose matches, report differences | Operator-run jobs; resumable and idempotent |
| DeuxMots read-only API | Return publication-eligible learning groups and cards in a stable application contract | Read a published content release; no calls to WiktApi while answering learner requests |
| Browser | Render selected group and manage the session deck | Load small group payloads; retain current interactions |

```mermaid
flowchart TD
    K[Kaikki / Wiktionary snapshots] --> I[Versioned import and validation]
    I --> W[(WiktApi lexical SQLite)]
    W --> A[Private WiktApi service]
    A --> E[Enrichment and review CLI]
    C[Existing selected CSV collection] --> D[(DeuxMots curated SQLite)]
    E --> D
    D --> P[Publish validated content release]
    P --> R[Read-only DeuxMots API]
    R --> B[Current flashcard UI]
    P --> S[Portable static export / rollback package]
    E --> M[Reviewed local pronunciation assets]
    M --> B
```

The browser never downloads the full WiktApi database or calls its public hosted instance. A failed enrichment job or stopped WiktApi service must not interrupt practice using the last published collection. Initially the publisher continues generating the existing static module; the read-only application API is introduced only after data parity is established.

Use the existing Python toolchain and standard-library SQLite for curated import/publishing and a small read-only API implementation. Keep its hosting interface replaceable; assess a production HTTP runner during the deployment milestone. WiktApi remains its own Node service/container. Avoid embedding or forking its internals unless the pinned upstream version requires a documented adapter.

## Source capability and feasibility baseline

Primary sources checked during planning:

- [WiktApi repository](https://github.com/TheAlexLichter/wiktapi.dev): server, code licence, routes and deployment files.
- [Language axes](https://wiktapi.dev/concepts/editions): edition determines explanation language; `lang` determines the word language.
- [Data pipeline](https://wiktapi.dev/concepts/data-pipeline): imported senses, sounds, translations and forms in SQLite.
- [Self-hosting](https://wiktapi.dev/guides/self-hosting) and [updates](https://wiktapi.dev/guides/updating-data): import and database activation lifecycle.
- [Kaikki raw data](https://kaikki.org/dictionary/rawdata.html) and [Wiktextract](https://github.com/tatuylonen/wiktextract): source extracts and field semantics.

These sources describe WiktApi as a structured API over imported lexical data, rather than a ready-made learner curriculum. Node 22 and native SQLite dependencies appear in the inspected Dockerfile. Source downloads, decompression, indexes, staging and rollback require substantially more disk than the compressed download; measure actual resource usage for the selected editions before choosing the production layout.

Pin an exact upstream revision and container digest. Documentation and repository commands differ (`pnpm` versus `vp`); the inspected Compose file names a `runtime` build target while the inspected final Docker stage is unnamed. Verify this against the pinned checkout and prove a clean build before adopting commands. Treat these as compatibility checks, not instructions to execute unverified deployment examples.

Import **English and French editions only** initially. Do not adopt a refresh command that silently expands the manifest to all editions. Establish a tested, repeatable staging-build procedure for the selected editions; avoid `--fresh` against a live database or after importing one edition if it would discard the other.

Previous live spot checks found definitions/examples/IPA/audio for English `reliable` and French `bonjour`; the exact phrase `make up your mind` returned 404. This is feasibility evidence only, not coverage measurement for our collection. Examples can be literary quotations, and audio can lack the preferred dialect. No field is assumed universally present.

## Data ownership and proposed model

The curated SQLite database becomes the canonical learning-content store after the cutover milestone. CSVs remain supported for interchange and bootstrap; they are not a second writable source of truth after cutover. Until then, existing CSV editing remains authoritative and database imports are staging work. Every record belongs to an explicitly selected collection so samples and private content cannot be mixed accidentally.

| Entity | Required purpose |
| --- | --- |
| `collections` | Stable collection ID, public/sample or private designation, schema/version metadata |
| `groups` | Existing stable group ID, language, title, display order, collection |
| `cards` | Existing language-scoped ID, protected prompt, language, chapter metadata, canonical status |
| `group_memberships` | Ordered card membership; retain distinct English unit records even if spelling repeats |
| `card_aliases` | Preserve references to French source rows currently omitted as duplicate cards |
| `content_items` | Definitions, equivalents, examples and usage notes, with language, field type, review state, origin and revision |
| `lexical_snapshots` | Upstream code revision, edition/source dump identity, download checksums, import date and schema version |
| `source_entries` / `source_senses` | Relevant raw responses retained with edition, word language, headword, POS, source locator and content fingerprint |
| `card_source_links` | Reviewed card-to-sense mapping, confidence, matching method and snapshot; multiple candidate links allowed |
| `pronunciations` | IPA, dialect/location tags, original notation, normalised display notation, lexical/phrase scope and review status |
| `audio_assets` | File identity, checksum, local path, MIME type, source page/URL, creator, licence and dialect; download/review state |
| `field_selections` | Explicit accepted field values/assets; editorial overrides outrank unreviewed imports |
| `enrichment_jobs` / `issues` | Per-card progress, retryable failures, ambiguities and unresolved matching work |
| `content_releases` | Immutable published selection, manifest/checksums, readiness metrics and rollback identity |

Use migrations and foreign keys. Do not use WiktApi's SQLite row IDs or sense-array positions as stable DeuxMots identifiers: they can change on rebuild. Prefer upstream sense identifiers when actually supplied; otherwise retain snapshot-scoped fingerprints plus enough source context to review remapping. Cross-edition senses require explicit alignment, not matching array positions or assuming one-to-one translations.

These are logical entities, not a requirement to create a separate table for every row in this design table immediately. Keep the initial schema small: normalise stable identities, relationships and selections, and retain variable upstream payloads as versioned JSON where that reduces complexity.

Preserve source text separately from original/adapted learner material. Import existing editorial/source notes with accurate review labels, including composed IPA; migration must not turn those into independently verified source transcriptions. Keep raw source IPA and tags even when display notation is normalised.

French source duplicates remain recoverable through aliases and import records. Preserve the current first-eligible-row behaviour during parity; do not silently redistribute cards across topics. Preserve existing group IDs during import rather than recalculating them after a title change.

## Enrichment and matching policy

Use these language routes, with URL-encoded headwords:

| Need | WiktApi request |
| --- | --- |
| English word with English definitions | `/v1/en/word/{headword}?lang=en` |
| French word with English definitions | `/v1/en/word/{headword}?lang=fr` |
| French word with French definitions | `/v1/fr/word/{headword}?lang=fr` |

1. Try exact headword/language/POS matching; preserve accents and case distinctions. Record lookup normalisation separately from the display prompt.
2. Try approved inflection/lemma mappings and curated aliases. Expressions containing placeholders need explicit canonical lookup forms. Search results generate candidates, not automatic acceptance.
3. Select the intended sense using the existing explanation, group context and POS. Ambiguous matches enter a review queue; never choose the first definition merely because it exists.
4. Retain multiple candidate definitions/examples/translations. Keep the reviewed short learner explanation and closest analogue as the default card content. Reject unsuitable register, obsolete senses and overly advanced examples for the chosen learner level.
5. Prefer explicitly labelled UK/RP English IPA/audio and suitable standard French records. Preserve dialect tags; an unlabelled IPA is not automatically British. Do not pair UK IPA with US audio and label both British. Missing preferred audio is reported and optional.
6. Treat phrase-level pronunciation independently from component words. Record a composition as editorial; do not present a word recording as the whole phrase. Existing reviewed IPA remains a fallback.
7. Retain gender, plural/inflected forms and usage/register where supported. These enrich details without replacing the selected sense.
8. Save proposals and diffs; promotion requires a recorded editorial decision. Re-running an import must not overwrite accepted content or overrides. Bulk acceptance is possible only under explicit, measured matching rules.

The worker reports total selected cards, then periodic counts/percentage, matches, unresolved items and available material. Persist checkpoints after each batch, use bounded concurrency/timeouts/retries, and distinguish missing data from transport failures. A retry resumes failed/pending lookups rather than starting the collection over.

For each field retain source snapshot, locator, original value, editorial changes, review decision and reviewer type/date. Copyright/licence status is independent of linguistic review.

## Application contract and UI

Keep `mountApp` and deck semantics independent from WiktApi's response schema. Add a data-provider boundary rather than spreading source fields throughout UI code.

Proposed read-only endpoints:

- `GET /api/v1/catalog`: selected published release ID, language/group metadata and coverage.
- `GET /api/v1/groups/{groupId}/cards?release={releaseId}`: publication-eligible cards for one group.
- `GET /api/v1/cards/{cardId}/details?release={releaseId}`: reviewed additional examples, grammar, pronunciations and source attribution.
- `GET /media/{assetId}`: reviewed local pronunciation file selected by opaque ID; never an arbitrary remote-URL proxy.
- `GET /healthz`: process readiness without private content; a separate internal readiness check validates the selected release.

Retain current card fields: `id`, `groupId`, `prompt`, `meaning`, `equivalent`, `example`, `ipa`, optional `dictionaryUrl`, French `explanationFr` and internal `chapter`. Add optional `partOfSpeech`, `gender`, `audio`, details availability and source references through a versioned adapter. Catalogue counts must describe publication-eligible cards, not all imported lexical entries.

The provider contract supports current static modules and the API. Group requests are cached by release in memory; preserve shuffling without replacement over the entire selected group. Cancel or discard stale responses after rapid language/group switching. Keep controls/loading/error states accessible and do not display a card from the previously selected group. A group/catalog release mismatch triggers a controlled refresh; a deck must never silently mix releases.

Keep the visible default card concise. Add a small labelled **Play pronunciation** control beside IPA, with no autoplay, keyboard support and a clear unavailable/error state. Show a dialect label when relevant. Stop playing audio on Next or group/language changes. Add an optional **More details** area after reveal for reviewed extra examples, grammar and source links. Details stay concealed until reveal; selected Oxford/Larousse links and stable word references remain available. Include usable source attribution rather than implementation terminology in the learner flow.

Do not expose raw imported HTML, arbitrary source URLs, full source payloads or review notes. Render text with the current safe text behaviour. Validate media types/size and approved sources during ingestion; serve only known assets. No live synthesis or text-to-speech fallback in this milestone.

## Deployment, updates and privacy

Run three roles on the self-hosted machine: WiktApi reference service, the read-only DeuxMots application service, and an on-demand enrichment/import worker. A same-origin reverse proxy routes UI/API/media traffic; WiktApi and worker interfaces remain private to the host/container network. The initial target remains a trusted LAN; HTTPS is required before any later public exposure.

Keep databases, source caches, staging files, media and backups outside application code and Git, in a configurable ignored data root. Store private review records separately from published content. A deployment intentionally exposes its selected learning material to its learners; it must not expose raw database files, other collections or administrative endpoints.

Use separate application-code and content-release lifecycles. During migration preserve the current tarball/static/systemd path. Add a database-backed deployment profile only after it has a tested installer/configuration and rollback. Database/media downloads are separate from the small application package; never hide multi-gigabyte downloads inside default `make build` or `make package`.

For each lexical update: acquire a maintenance lock, download the selected edition manifest, verify sources/checksums, build a new staging database, validate schema/integrity/counts and representative lookups, then activate the compatible code/database pair with a controlled restart and retain the previous pair. Do not promise zero downtime with a single service restart. The running service must not import into its live database.

For each learning-content update: enrich from the candidate lexical snapshot, review changes, validate selected fields/assets and coverage, publish an immutable content release, then switch the current release pointer. Keep old releases available long enough for existing sessions or require an explicit reload. Lexical updates never automatically replace learner-facing content.

Back up the curated database using a SQLite-consistent backup or immutable release copy, together with selected media, manifests, mappings and overrides. Back up the upstream revision/dump identities; retain or regenerate the lexical database according to measured recovery cost. Test restoration and paired code/schema rollback, not just backup creation.

The WiktApi software licence does not license all dictionary content or audio. Track text reuse terms, distinguish examples from quoted works, and review individual recording licences/credits. Extend the existing attribution notice and provide asset-level provenance when required. Materials without adequate reuse information stay unselected. Verify that WiktApi retains required metadata; keep a sidecar from source extracts or Commons metadata when it does not.

## Proposed commands and repository changes

These names are design targets, not implemented commands:

| Command | Intended result |
| --- | --- |
| `make lexicon-setup` | Build pinned WiktApi service tooling; explicit network operation |
| `make lexicon-import EDITIONS=en,fr` | Stage/validate a selected lexical snapshot, with progress and resource preflight |
| `make lexicon-start` / `make lexicon-stop` | Manage the local reference service independently of the app |
| `make dictionary-import DICTIONARY_DIR=...` | Bootstrap the explicitly selected curated collection from CSV |
| `make dictionary-enrich COLLECTION=...` | Produce resumable proposals and coverage/review reports |
| `make dictionary-review COLLECTION=...` | Inspect and accept/reject proposed field/sense changes through a CLI |
| `make dictionary-publish COLLECTION=...` | Validate and publish a content release; emit compatible static export |
| `make dictionary-export COLLECTION=...` | Export documented CSVs and mappings for portability |

Retain `make build`, `tests`, `lint`, `start`, `stop`, `package`, `check`, and `clean`. Public samples remain the default for every applicable command. Private selection is always explicit; missing requested input fails rather than substituting another collection. Ordinary builds/tests require no internet or full lexical database. `clean` removes disposable build output, never curated databases, media, input CSVs or backups. Add explicit service/profile options rather than changing `make start` to launch a large import unexpectedly.

Expected implementation areas: `scripts/build_dictionary.py` export adapter, new Python import/review/publish tooling and migrations, `src/main.js` provider selection, `src/app.js` optional details/audio and asynchronous group handling, a separate API handler/module alongside `scripts/server.py`, deployment manifests/service configuration, package checks and design/usage docs. The current exact static-asset allowlist must be adapted deliberately for API/media routes while maintaining protection for private files.

## Milestones and acceptance criteria

| Step | Deliverable | Exit criteria |
| --- | --- | --- |
| 1. Prove pinned self-hosting | Version manifest, tested container/service build, English/French staging database, resource report | Both editions queryable; measured peak disk/RAM/import time and lookup latency on intended hardware; upstream build/configuration discrepancies resolved |
| 2. Preserve current content | Curated schema/migrations, CSV importer/exporter, stable-ID mapping and baseline export | Every selected row/reference and group preserved; English and French duplicate aliases retained; same eligible decks/coverage as the current builder; sample/private isolation proven |
| 3. Measure and enrich | Source adapter, resumable jobs, candidate matching, review CLI and provenance | Complete collection coverage report, all rows assigned a result, no silent first-sense selection or overwritten overrides; representative dialect/phrase checks and redistribution metadata validated |
| 4. Publish enriched static release | Accepted selections, extra material, content manifest, compatible export and notices | Existing practice works without WiktApi running; required field/review parity, clean counts and reproducible release from the selected snapshot |
| 5. Switch data loading | Read-only API, static/API providers, optional details controls | Identical deck/reset/reveal/reference behaviour; per-group payloads; stable release handling; unavailable details handled without blocking study |
| 6. Deploy and exercise recovery | Installation/update guide, service profiles, backups, monitoring and previous-release retention | Real Linux deployment, phone/LAN acceptance, reference-service outage check, restore and rollback drill; default sample/static distribution still works |

Each milestone must cover its whole selected scope before being reported complete. Internal batches are checkpoints, not completion. Resolve the exact row-level review queue or record deliberate retained-current-content decisions; do not require every word to acquire audio or an upstream phrase entry when none exists. Report those optional coverage limits honestly.

## Verification and release gates

- Migration parity: stable card/group IDs, order, memberships, duplicate semantics and exact current selected fields preserved before enrichment. Export/re-import is lossless for the legacy fields; richer mappings remain in the database/sidecar, not silently dropped by CSV export.
- Contract fixtures: English/French editions, homographs/POS differences, polysemy, inflections, accents/apostrophes, expressions/placeholders, missing fields, ambiguous cross-edition senses, malformed responses and transport failures.
- Import resilience: restart/retry/idempotency, interrupted downloads/transactions, bounded memory, duplicate imports, locked databases, insufficient disk, incompatible schema and failed staging validation. Faults leave the published release usable.
- Content report: requested/available/reviewed counts separately for definitions, examples, equivalents and IPA; field-level provenance and unresolved proposals; no claim of complete course coverage from large raw entry counts.
- API/UI: all existing tests plus loading failure, fast switching/races, stale-release handling, details concealment, audio focus/playback lifecycle, keyboard controls and small-screen checks. Normal study makes no public dictionary API request.
- Deployment: public samples by default; no raw database/CSV/review/admin access; only selected media served; archive attribution and clean metadata; reference service unavailable; application restart, content rollback and restored backup on the target machine.
- Performance: record the existing baseline, then set hardware-specific release budgets for group load, API latency, memory and import disk usage in milestone 1. Measure them with the final two-edition dataset rather than promising unmeasured numbers.

## Implementation starting point

Start with milestone 1 only: obtain a pinned upstream checkout, prove the selected-edition staging import and API contract, and record capacity/compatibility findings. Keep the running DeuxMots deployment and completed dictionaries intact. Use that evidence to finalise deployment commands and schema adapters, then execute milestones 2–6 in order. No manual migration of private words into tracked fixtures or public documentation is required.


## Review corrections and first-release gate (2026-12-15)

Publication eligibility and linguistic review are independent. Bootstrap records an explicit
`retained_legacy` publication decision for every currently playable card and leaves linguistic
review `unreviewed`. Incomplete rows remain `incomplete`; suppressed rows remain `duplicate`
with a mapping to the retained reference in BOTH languages. Neither is deleted. New fields,
replacement values and newly eligible cards require an explicit acceptance, reviewer, date,
reason and reuse decision. A missing lookup never revokes a retained card.

The first release is the ENTIRE explicitly selected existing collection, with accepted additions
incrementally applied. Audit all source rows, including incomplete and duplicate outcomes.
Store original CSV bytes, headers, raw cells, row order, metadata and per-row checksums separately
from the exact builder payload (including filtered French explanations). Internal keys are
collection + language + reference; displayed references remain unchanged. Groups retain imported
IDs through renames. English duplicate keys include unit; French duplicate keys are global.

### CSV cutover and subsequent editing

Record SHA-256 of both inputs and each raw row at bootstrap. Before cutover, re-read inputs,
report added/removed/changed IDs and ordering, and compare their regenerated payload with the
staged baseline. CSVs remain authoritative. If both a CSV row and a curated selection changed,
stop for explicit reconciliation; never overwrite either side. Preserve a backup of both revisions
and record the chosen resolution. Freeze CSV edits for final synchronization, rerun the full
inventory and payload parity check, then explicitly mark the database canonical. Any changed
checksum between synchronization and cutover fails. Export raw CSVs and mappings for recovery.
After cutover reject bootstrap/sync writes. Planned editorial commands are `card-add`,
`card-correct`, `group-rename` and `membership-move`: each requires collection, stable reference,
expected revision and an explicit recorded decision. Renames update titles, not IDs; moves
update membership/order, not card identity. These commands now exist in the opt-in CLI with revision checks and audit records. Do not perform real cutover before the staged acceptance gates pass; see [workflow](dictionary-workflow.md).

### Alignment and coverage

Each accepted detail must identify snapshot, edition, entry, sense fingerprint/identifier,
part of speech, word form, source locator, original value and reviewer. Examples, translations,
grammar and pronunciations require their own scope/alignment; headword-only matches are proposals.
Cross-edition matches require a recorded alignment decision. Preserve current values when unsure.
Label alternative meanings as alternatives, never merge their examples into the primary sense.
Measure requested, lookup-found, candidate-available, accepted and actually published counts
separately for each field and language. Set numerical enrichment targets only after a real
selected-collection coverage run; zero measured accepted fields is zero enrichment, not success.

### Version 1 wire contract, availability and recovery

JSON responses carry `schemaVersion: 1`, `collection` and immutable `release` identifiers.
Catalog contains ordered `groups`, `frenchGroups` and legacy `coverage`; group responses contain
`groupId` and ordered `cards`; details contain `cardId` and accepted `details`. Card fields retain
the legacy contract. Error JSON is `{error: {code, message}}`: 400 invalid/missing release,
404 unknown route/group/card, 410 unavailable release, 503 no valid published release.
Release-pinned requests must never fall through to the current release. Retain every release
until an operator explicitly expires it; retain the active release and at least its predecessor
indefinitely. Expired sessions get 410 and an explicit reload path, never mixed decks.

Clients use bounded timeouts and one retry for transport/5xx failures; no retry for 4xx. A failed
new group load hides the previous card, keeps selectors usable and offers retry. Already loaded
groups can continue from memory. Do not silently switch collection or release during an outage.
Static mode is an explicit rollback package generated alongside API JSON from the SAME immutable
release, including accepted detail text, attribution and selected local audio. It must run without
CSV inputs, the curated database, WiktApi or API availability. Verify checksums before serving.

Milestone 1 remains a prerequisite to claiming a WiktApi-backed enrichment release. If its
infrastructure is unavailable, independent offline migration/provider work may proceed behind
an opt-in profile, but must not be described as verified self-hosting or production cutover.


## Implementation baseline (2026-12-16)

Offline staging, audited editorial commands, immutable API/static releases and provider/UI support are implemented; see [workflow](dictionary-workflow.md). Public samples only: 20/20 source rows audited and playable with `retained_legacy`, six groups, no accepted upstream additions. Fixture tests do not count as lexical coverage or target-server verification. Real local two-edition import and query verification are complete for English/French word languages (see below). Private-collection coverage and sense review, final runtime verification, production cutover and target-server recovery remain open.

Pinned build and synthetic two-edition smoke proof are recorded in [local proof](wiktapi-proof.md). They do not close the full-edition capacity/coverage gate.

2026-12-16: the real local import now contains 4,209,985 English/French entries from both
complete source archives, with source hashes, zero skipped selected rows, database integrity
and count parity verified. The local reference API is queryable; 30/30 public-sample lookups
matched and 29/30 returned examples. These are candidate counts, with zero accepted fields.
See [measured proof](wiktapi-proof.md) and [reproduction commands](lexicon-reference.md).
Original archives preserve other word languages and metadata. Target-server capacity/recovery,
slim runtime verification, field/sense/licence review and any private collection selection remain
open; no production deployment or curated cutover occurred.
