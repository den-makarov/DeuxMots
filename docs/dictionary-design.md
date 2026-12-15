# Dictionary and group selection design

## Objective and scope

The learner is at an intermediate level in English and a beginner level in French. Replace the symmetric translation-only model with two learning modes: selectable unit groups for English and broad beginner topic groups for French. This experience is now implemented. Each selected dictionary has its own completion records. Existing-row completion is separate from optional future vocabulary expansion and target-server acceptance.

## Learning modes

### English vocabulary

Show an English word or phrase and, when reviewed pronunciation data is available, its English IPA transcription. Reveal an English explanation, an English example sentence, and the closest useful French equivalent, including a note when it is approximate or depends on context. Do not assume a one-to-one translation. Keep an Oxford Learner's Dictionaries link for the English prompt. Explanations and examples must be appropriate for an intermediate learner and reviewed for clarity and accuracy.

### Beginner French

Show a French word or phrase and, when reviewed pronunciation data is available, French IPA; reveal an English meaning or explanation and an example suited to a beginner. Use a supplied Larousse entry URL when available, otherwise link to a Larousse word lookup using the URL-encoded prompt.

French uses broad topic groups of beginner words and phrases, targeting 20–30 eligible cards per group in full collections. Keep topics familiar, such as people, days, time, quantity, and feelings. Add topics such as food, transport, countries, or animals as the collection grows; do not create empty topics or pad unrelated words merely to meet a count. The public ten-word demo uses smaller groups. Include context or usage notes when a term cannot be understood in isolation.

## Current collection state and application transition

The English CSV has `id`, `unit`, `term`, `meaning`, `french analogue`, and `use example eng`. The French CSV has `id`, `chapter`, `word`, `translation`, `sentence example`, `explanation eng`, `explanation fr`, and `group`. The repository includes ten original English samples in three groups and ten French samples in three topics. Full or personal datasets are kept in the ignored `data/private/` directory; their review and completion state are local to that dataset. Numeric IDs are stable within each language, so references must pair the language with the ID. Unit names identify English groups. The French `chapter` field is internal metadata only; `group` contains the learner-facing topic. Older CSVs without a `group` column use a single Beginner French group. An explicitly empty topic is invalid. Structural completeness does not imply independent language review. Preserve existing row order where practical.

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

Validate required fields, supported languages, unique group and entry IDs, valid group references, duplicates within a practice deck, safe HTTPS dictionary URLs, and malformed data. An English entry may intentionally occur in multiple groups; use distinct membership records rather than treating that as an accidental duplicate. French duplicates are merged across the whole collection using normalized word/translation pairs; the first eligible row determines group membership. Keep duplicates in the same topic and review ambiguous candidates. Explain incomplete or invalid bundles without silently discarding content.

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
