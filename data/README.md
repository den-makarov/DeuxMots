# Dictionary inputs

The [WiktApi migration plan](../docs/wiktapi-migration-plan.md) proposes a future curated database and richer lexical sources. These CSV schemas and explicit sample/private selection rules remain the current supported workflow until that migration is implemented.

The public repository contains only small, original sample dictionaries in `samples/`: ten English words in three groups (four, three, and three words) and ten French words across three small topic groups. Samples demonstrate the application and CSV format; they are not a ranked vocabulary course.

## Select inputs

Public sample data is always the default, even when private files exist:

```sh
make build
make start
make package
```

Keep full or personal collections under `data/private/`, which is ignored by Git. That directory is not included in a fresh clone. Select it explicitly for local practice or an intended deployment:

```sh
make build DICTIONARY_DIR=data/private
make start DICTIONARY_DIR=data/private
make package DICTIONARY_DIR=data/private
```

Each directory supplies `english-terms.csv` and `french-candidates.csv`. To select files independently, including files from different collections:

```sh
make build ENGLISH_CSV=data/private/english-terms.csv FRENCH_CSV=data/samples/french-candidates.csv
```

The same variables work with `start`, `tests`, `check`, and `package`. The Python converter can also be used directly:

```sh
python3 scripts/build_dictionary.py --data-dir data/private
python3 scripts/build_dictionary.py --english-csv path/to/english.csv --french-csv path/to/french.csv
```

An optional `--output` chooses a generated module location; the app expects the default `src/dictionaries.generated.js`. The converter reads the normalized CSV format below; it does not download or scrape websites. Convert other formats to these columns before building.

## CSV format

English requires `id`, `unit`, `term`, `meaning`, `french analogue`, and `use example eng`. `unit` is a human-readable English group name. Entries need all these fields to appear in practice. Keep numeric IDs unique and stable within each language; do not renumber an existing collection during edits.

English CSVs without course columns keep their original group IDs under Pre-intermediate → Words.
To publish more branches, add both `levelId` and `typeId` and fill them for every row using
the [curriculum keys](../docs/dictionary-design.md#english-curriculum-model). Unit titles can
repeat across branches. Card IDs must remain unique across all English branches.

French requires `id`, `chapter`, `word`, `translation`, `sentence example`, `explanation eng`, and `explanation fr` headers. Only `word` and `translation` are required for a card to be eligible; supporting text may be empty. `chapter` is internal metadata. Add a `group` column containing a broad topic name for every row. Older files without that column use one fallback group, Beginner French; an explicitly blank group is rejected. Group titles are case-sensitive. French exact word/translation duplicates are merged globally, with the first eligible row determining topic membership. Keep duplicate candidates in the same topic.

Both languages accept an optional `ipa` column, without enclosing slashes. All public samples include it: British English for English prompts and standard French for French prompts. Alternative collections must supply their own pronunciations; the builder does not infer IPA. French also accepts an optional `dictionaryUrl` with a reviewed HTTPS Larousse French-entry URL. When absent, the app links to Larousse using the URL-encoded French prompt; phrases or inflected forms may require a dictionary search. Use standard CSV quoting for commas, quotes, or multiline fields. The builder rejects malformed rows and duplicate IDs, reports incomplete entries, merges repeated French word/translation pairs, and writes the generated module atomically.

## Private data and distribution

`data/private/`, generated modules, and `dist/` are ignored by Git. Cleaning build outputs does not remove private inputs. Choose private inputs explicitly each time: a subsequent default build or package uses the public samples again.

A build made from private inputs contains those selected words in its generated browser module and deployment archive. Gitignore keeps local files out of normal Git commits; it does not hide data from people using that deployment. Only share a private-data package with its intended audience. Default release checks and packages use samples.

## French topic size

Full French collections should use broad, meaningful topics with 20–30 available cards after duplicate removal and incomplete-entry filtering. This is an editorial target, not a build restriction: public samples and a topic still being collected may be smaller. The builder preserves topic order from the CSV and reports coverage per topic in the generated module. Existing word IDs and supporting fields stay stable when changing topics.

## Completing an existing dictionary

Use the [reusable AI agent task](../docs/dictionary-completion-task.md) with the path to one CSV. It covers both schemas, full-file completion, pronunciation, reviewed French links, quality checks, preservation of stable IDs, and private progress notes. Completing existing entries and expanding vocabulary into new topics are separate tasks. Keep audits of full collections beside their ignored private inputs rather than in public documentation.
