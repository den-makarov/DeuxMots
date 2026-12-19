# Dictionary and group selection design

## Objective and scope

The existing courses are Pre-intermediate English and beginner French. Replace the symmetric translation-only model with two learning modes: selectable unit groups for English and broad beginner topic groups for French. This experience is now implemented. Each selected dictionary has its own completion records. Existing-row completion is separate from optional future vocabulary expansion and target-server acceptance.

## Learning modes

### English vocabulary

Show an English word or phrase and, when reviewed pronunciation data is available, its English IPA transcription. Reveal an English explanation, an English example sentence, and the closest useful French equivalent, including a note when it is approximate or depends on context. Do not assume a one-to-one translation. Keep an Oxford Learner's Dictionaries link for the English prompt. Explanations and examples must be appropriate for the selected level and reviewed for clarity and accuracy.

### Beginner French

Show a French word or phrase and, when reviewed pronunciation data is available, French IPA; reveal an English meaning or explanation and an example suited to a beginner. Use a supplied Larousse entry URL when available, otherwise link to a Larousse word lookup using the URL-encoded prompt.

French uses broad topic groups of beginner words and phrases, targeting 20–30 eligible cards per group in full collections. Keep topics familiar, such as people, days, time, quantity, and feelings. Add topics such as food, transport, countries, or animals as the collection grows; do not create empty topics or pad unrelated words merely to meet a count. The public ten-word demo uses smaller groups. Include context or usage notes when a term cannot be understood in isolation.

## English curriculum model

The [level and type selectors](application-design.md#english-levels-and-vocabulary-types)
organize the English course within the selected collection. A collection remains the boundary
between private and sample data. Each English group belongs to exactly one level/type pair.
Use stable keys separate from display labels and preserve the published order of both lists.

- Levels in order: `elementary`, `pre-intermediate`, `upper-intermediate`, `advanced`.
- Types in order: `words`, `collocations`, `idioms`, `phrasal-verbs`.

| Type | Learning goal | Illustrative prompt | Supporting detail after reveal |
| --- | --- | --- | --- |
| Words | Understand one meaning in context | reluctant | Part of speech and usage |
| Collocations | Recall a natural combination | strong evidence | Which words go together and a typical context |
| Idioms | Interpret an expression as a whole | on the same page | Figurative meaning, situation and register |
| Phrasal verbs | Use a verb with its particle | turn something down | For the refusal sense, show object position and a pronoun example such as “turn it down” |

These are illustrative examples only. The reviewed teaching goal determines placement.
An idiomatic phrasal verb can have both properties. Give its group one primary type and use
optional descriptive tags for other properties. Do not infer a type from spaces or a lexical
entry's part of speech. A new sense or distinct teaching objective can have a new card with
its own reference and examples. Keep the existing card and its evidence independent.
Preserve the current English prompt, reveal fields and review rules across all four types.
For expressions, align meaning, example and translation to the whole expression. Keep grammar
and hints that disclose the answer behind reveal. Missing phrase recordings never block practice.

### Catalog and migration

1. Treat existing English groups as `pre-intermediate` / `words` when reading a legacy
   release. Apply this default only to the original course. Future imports must specify
   placement explicitly. Keep the old source bytes and release checksums intact.
2. Store the level and type keys on groups. Derive the available choices from playable groups.
   Reuse the existing group order within a branch. Give new groups opaque, persistent IDs
   unique across the collection so two courses can both contain “Unit 1”. Scope import
   grouping and duplicate detection to the actual group ID, including when titles repeat.
   Allocate new card references across the language without restarting numbering per level.
3. Publish ordered level/type labels and the default selection in the catalog, with
   `levelId` and `typeId` on English groups. Keep the static export equivalent. Resolve
   the selected group locally, then use the existing release-pinned group endpoint and
   cache key. Card payloads need no repeated level metadata. Keep French groups unchanged.
4. Ship readers that understand the new metadata before publishing multiple branches.
   A legacy reader would mix groups with identical titles. Require a compatible client
   or serve the original branch alone to legacy readers before expanding the catalog.

Acceptance checks include exact legacy deck parity, duplicate unit names in separate branches,
a new Elementary branch without a default change, empty branch filtering, type fallback,
language switching, late responses, and identical API/static selection and shuffle behavior.

## Current collection state and application transition

The English CSV has `id`, `unit`, `term`, `meaning`, `french analogue`, and `use example eng`. The French CSV has `id`, `chapter`, `word`, `translation`, `sentence example`, `explanation eng`, `explanation fr`, and `group`. The repository includes ten original English samples in three groups and ten French samples in three topics. Full or personal datasets are kept in the ignored `data/private/` directory; their review and completion state are local to that dataset. Numeric IDs are stable within each language, so references must pair the language with the ID. The combination of level, type and unit name identifies an English group during import. The French `chapter` field is internal metadata only; `group` contains the learner-facing topic. Older CSVs without a `group` column use a single Beginner French group. An explicitly empty topic is invalid. Structural completeness does not imply independent language review. Preserve existing row order exactly during migration.

The Python build step reads and validates CSVs selected with `--data-dir` or independent `--english-csv` and `--french-csv` paths. The default directory is `data/samples`; private collections are never selected automatically. Make exposes this through `DICTIONARY_DIR`, `ENGLISH_CSV` and `FRENCH_CSV`. It generates `src/dictionaries.generated.js` for the browser. Group IDs derive deterministically from their language and unit/topic titles; renaming a unit changes its group ID. English entries require a term, meaning, French analogue, and English example before being available for practice. French entries require a word and translation; show supplied supporting fields, omitting formulaic explanation placeholders. Content remains visibly labeled as draft. Keep incomplete entries out of practice and report counts for English and French groups; do not present an incomplete collection as finished. The public sample CSVs supply IPA for every word in British English or standard French as appropriate. Alternative inputs may omit IPA; do not fabricate missing pronunciations. Keep an Oxford search link for English. French cards use an explicit Larousse URL if supplied, otherwise a word lookup; phrases and inflected forms may need a manual search.

## Build input selection

`make build` always uses the bundled dummy/sample dictionary folder `data/samples` by default. The presence of local full dictionaries does not change that default. To generate the application data from full dictionaries, pass the folder explicitly:

```sh
make build DICTIONARY_DIR=data/private
make start DICTIONARY_DIR=data/private
make package DICTIONARY_DIR=data/private
```

The folder must contain `english-terms.csv` and `french-candidates.csv` in the documented schemas. `DICTIONARY_DIR` also accepts an absolute folder path. A missing or invalid selected input fails the build rather than falling back silently. Subsequent invocations without the argument use dummy samples again. Full inputs under `data/private`, generated browser modules, and packaged output remain ignored by Git.

## Group selection and practice

- Select English or French first. In English mode, select a unit group with a stable ID, title, and ordered entries. In French mode, select a broad topic group; chapter numbers are not learner-facing groups.
- Default to English and the first available English group. Do not show empty groups as available. If the selected mode has no eligible cards, show a clear empty state and disable card actions.
- Shuffle without replacement within the selected group in either language; reshuffle after exhaustion. Switching language or group resets the deck and conceals the answer. Switching language selects that language’s first available group; reload clears session state.
- Reveal with an accessible button, then show the explanation, example, equivalent and language-appropriate dictionary link. The next card starts concealed. Use language attributes on English and French text, readable contrast, visible focus, keyboard controls and mobile layouts.

## Data model

See [dictionary input selection and CSV schemas](../data/README.md). Generated modules and deployment output are ignored by Git. A package contains the selected compiled data but not the input CSV directories; private data is therefore visible to users of a private-data deployment.

Use separate portable local data modules or JSON files for group metadata and entries. English and French groups have stable `id`, `title`, and total/available/incomplete/duplicate counts. The generated module keeps English metadata in `groups` and French metadata in `frenchGroups`. French entries retain `chapter` solely as internal metadata. A generated entry has a stable language-scoped `id`, `groupId`, `prompt`, `meaning`, `equivalent`, and `example`, with optional `ipa` and French `dictionaryUrl`. French entries also retain `chapter` and `explanationFr`. Prompt, meaning and example languages are derived from the selected mode; they are not separate generated fields. Usage guidance belongs in the supported explanatory fields. Mode determines which fields are required and how they are labeled. Avoid inventing pronunciations, examples, or dictionary URLs when they have not been reviewed; represent missing optional data explicitly. Keep review status separate from learner-facing content.

Validate required fields, supported languages, unique group and entry IDs, valid group references, duplicates within a practice deck, safe HTTPS dictionary URLs, and malformed data. An English entry may intentionally occur in multiple groups; use distinct membership records rather than treating that as an accidental duplicate. French duplicates are merged across the whole collection using normalized word/translation pairs; the first eligible row determines group membership. Preserve existing duplicate-to-card mappings and topic memberships during migration; review ambiguous candidates without moving them automatically. Explain incomplete or invalid bundles without silently discarding content.

## Content quality and remaining work

1. Review vocabulary, meanings, pronunciations, examples and French equivalents. Resolve ambiguous terms and preserve useful gender and register information.
2. Complete missing English fields and report coverage for each group.
3. Review the French beginner collection and its supporting descriptions, including duplicate candidates.
4. Validate the data and test English group changes, French topic filtering, mode switches, deck exhaustion, empty states, keyboard interaction and narrow screens. Verify dictionary destinations.
5. Complete packaging and deployment checks and keep usage documentation current.

The previous 3,000-pair assumption is superseded by the two language-specific collections.

## Implementation verification

JavaScript tests cover group filtering, language changes, concealed answers, French topic filtering, empty/error states, and session shuffling. Python tests cover CSV validation, input selection, coverage, exact duplicate handling, placeholder omission, and the public sample size/group limits. `make package` includes the generated data module, so the extracted application runs without CSV conversion, Node.js, or npm. The packaged server requires Python 3.9+; `install.sh` installs the bundled static JavaScript files for systemd. No service installation is needed for local package checks.

## User-trial readiness

`make check` runs dictionary validation, JavaScript and Python tests, ESLint, packaging, and a standalone HTTP smoke check. Cards expose a language-scoped word reference for feedback. Initial controls remain disabled until data loads; import failures display a useful error. The test server serves only application assets and disables caching so reloads pick up updates. The package includes self-contained deployment instructions. Follow [the trial guide](user-testing.md) for target-server acceptance and user feedback; draft content review remains a separate task.


## Trial gate and content-task closure

The software trial gate is separate from full dictionary completion. A trusted-LAN internal trial may use the selected eligible draft cards after automated/package checks and browser checks pass. Missing entries and pronunciation remain tracked content work; this does not make a draft dictionary complete. Target-server installation and separate-device acceptance must still be performed for each release.

Follow the [completion task](dictionary-completion-task.md) to close bounded filling tasks only when their saved fields and recorded review/source evidence agree. Integration is not closure. Keep source exceptions and separate curation/expansion follow-ups visible in ignored private task records; public design documentation must not reproduce the full dictionaries or private per-word audits.

Pronunciation review may use cached openly licensed lexical evidence. Keep exact source forms separate from editorial stress, notation changes and phrase composition; do not describe derived expressions as independently attested. Retain applicable attribution and data licences in the packaged `THIRD_PARTY_NOTICES.md`. Existing-row completion is separate from optional vocabulary expansion and target-server acceptance.

## Planned database migration

See the [self-hosted WiktApi migration plan](wiktapi-migration-plan.md) for the proposed source/curated database boundary, sense matching, richer pronunciation/example/grammar records, review and publication workflow, and phased acceptance criteria. Preserve the existing CSV collection and identifiers during bootstrap. CSVs become interchange exports only after an explicit curated-database cutover; they remain the current source of truth until then. WiktApi imports are replaceable reference snapshots, not editable curriculum tables, and the full imported dictionary is not automatically added to practice groups.


## Opt-in migration implementation (2026-12-15)

The [dictionary workflow](dictionary-workflow.md) implements lossless staging, explicit retained-legacy publication, audited cutover/editing commands, immutable API/static releases and optional details/audio. Static CSV commands remain the default. The sample release preserves 20 playable cards; no upstream enrichment or production deployment is claimed. See the migration plan for remaining gates.

## Private collection merge policy

The 2026-12-16 [application design](application-design.md) fixes the vocabulary scope to the
previous private collection. Existing group sizes and order take precedence over earlier topic-size
or expansion suggestions in this document. No new headwords, groups, memberships or sorting are
introduced by lexical enrichment. The implementation must establish the exact input pair and
capture its raw inventory and generated baseline before applying any decisions.

### Match before selecting fields

For each source row, use its prompt, language, existing meaning, translation, example and grammar
to establish the intended sense. Search the local snapshot for the exact expression and form first.
Case/Unicode normalization is a search aid, not permission to change the displayed prompt. Lemma,
inflection and spelling-variant matches require explicit relationships. A phrase must not inherit
whole-phrase meaning or pronunciation by combining unrelated word entries.

Retain candidate entry and sense evidence, including edition, word language, POS, form, usage
labels and snapshot fingerprint. Use read-only SQLite or original source metadata when the API
omits entry-level POS. Never select the first result by default. English- and French-edition senses
need independent alignment; equal headwords or array positions do not prove the same meaning.
When the private material itself is contradictory, preserve it pending a recorded correction.

### Field selection and quality

A candidate must first pass sense/form alignment, appropriate field language, source traceability
and reuse checks. Then compare it with the existing value for accuracy, naturalness, learner level,
clarity and useful context. Prefer the existing value when both are suitable; prefer a demonstrably
better supported value when correcting an error or improving clarity. Do not prefer a source merely
because it is newer, longer or has more senses. Explicit accepted editorial overrides persist across
snapshot updates until deliberately superseded.

| Field | Selection requirements |
| --- | --- |
| Meaning/explanation | Preserve the selected sense and register. Keep the primary explanation concise; additions for different senses are explicitly labeled alternatives. A simplified/adapted explanation is recorded as editorial text with its source, not as a source quotation. |
| Translation/equivalent | Match the selected sense, POS and context; retain gender and approximation notes. A gloss in another edition is not automatically a translation. Do not create a supposed bilingual example by pairing unrelated sentences. |
| Example | Demonstrate the chosen sense with natural language suitable for the learning mode. Preserve useful existing examples. Additional accepted examples retain their own sense link and source; quoted literary material needs appropriate reuse review. |
| IPA | Verify exact prompt/form and pronunciation variety, preserving original notation and tags. Existing phrase composition or editorial notation remains labeled as such. Corrections require evidence; absent evidence leaves existing IPA intact. |
| Recording | Verify word/form, pronunciation/dialect and compatibility with displayed IPA; POS/sense matters for heteronyms. Use existing documented variety, otherwise a reviewed British English/standard French default consistent with current samples; label regional alternatives. Never imply that a differently tagged recording is the displayed pronunciation. |
| Grammar | Attach POS, gender, countability, inflections and usage labels to the correct sense/form. Do not collect contradictory tags from unrelated entries into one card. |

Store primary and additional selections separately. Pronunciations may be entry/form-scoped when
the source supports that scope; do not fabricate a sense ID for a shared pronunciation. Record
why it applies to the card's sense. Unknown dialect or ambiguous alignment stays unresolved.

For recordings, verify the source page, creator, licence/required attribution and actual playable
asset before acceptance. Store selected files with checksums, media type, source URL and release
membership. Retain multiple variants only when useful and clearly labeled; use one preferred
recording by default. Broken links or unavailable rights result in a text/IPA-only card. Browser
speech synthesis and generated speech are not implicit fallbacks in this design.

### Decisions, preservation and reporting

Every field has a recorded outcome: retain existing, accept fill, accept replacement, reject,
ambiguous, unavailable or not applicable. Acceptance records reviewer, date, reason, prior/new
values, source snapshot/entry/sense or pronunciation scope, and reuse evidence. All original
private values and raw source rows remain recoverable; do not concatenate conflicting content.
Keep per-word decisions in ignored private storage, never tracked documentation or fixtures.

`retained_legacy` preserves publication eligibility without asserting linguistic review. A retained
card stays playable even if all reference lookups fail. Every new or replaced field requires
recorded acceptance. A formerly incomplete existing row becomes playable only after accepted
required fields and an explicit eligibility decision; a suppressed duplicate stays mapped to the
same retained card unless a separate editorial change is authorized.

Audit the entire selected inventory. For each language and field report the total requested,
existing, matched, aligned, accepted and published counts, plus retained/unresolved outcomes.
Separate verified local audio from mere source links, and exact-form IPA from composed notation.
Global lexical coverage and public-sample matches are not private-collection completion metrics.
Set numerical improvement targets after that measurement, and report remaining gaps explicitly.

Compare the published release against the baseline: identical card references, prompts, group IDs,
titles, group order and ordered memberships, except separately accepted eligibility changes for
existing incomplete rows. Every content difference must resolve to a recorded acceptance. The
API and static rollback must contain the same chosen fields and local audio. Future lexical
refreshes generate a new review queue and cannot silently change the published selection.
