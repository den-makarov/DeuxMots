# Local open dictionary

The reference dictionary is Wiktionary, distributed as Kaikki/Wiktextract JSONL dumps.
WiktApi is the pinned query server and importer; it does not supply a bundled dictionary.
This workflow downloads both English and French editions and indexes their English and French
word-language entries. Complete compressed originals, including other word languages and source
metadata, remain in ignored `data/local/lexicon/downloads/`.

These are reference entries, not automatically approved flashcards. Multiple parts of speech,
senses, inflections and editions mean entry counts are not unique-word counts. Existing learning
cards and the running installation are unchanged. Example quotations and individual recordings
need their own reuse review; the software licence does not license their content. Sources:
[Kaikki raw data](https://kaikki.org/dictionary/rawdata.html) and
[Wiktionary copyright terms](https://en.wiktionary.org/wiki/Wiktionary:Copyrights).
Audio URLs are retained; recordings are not downloaded by this import.

## Reproduce

First build the pinned image using [the proof instructions](wiktapi-proof.md). Downloads are
explicit network operations; ordinary builds and tests remain offline. The downloader pins source
sizes and ETags and resumes saved HTTP ranges. If the upstream snapshot changes, it fails rather
than mixing snapshots. Retain the original archives and their measured SHA-256 reports.

```sh
python3 -u scripts/download_lexicon.py
python3 -u scripts/stage_lexicon.py --edition en
python3 -u scripts/stage_lexicon.py --edition fr
python3 - <<'PY'
import json
from pathlib import Path
root = Path('data/local/lexicon')
reports = {e: json.loads((root / (e + '-source-report.json')).read_text()) for e in ('en', 'fr')}
expected = {e + ':' + lang: stats['entries'] for e, report in reports.items() for lang, stats in report['wordLanguages'].items()}
(root / 'staging/expected-counts.json').write_text(json.dumps(expected, indent=2) + '\n')
snapshot = {'codeRevision': '886100d7fbddb1af4e50f5df414ed04f6522c7e7', 'schemaVersion': 4,
            'wordLanguages': ['en', 'fr'],
            'dumps': {e: {'source': r['source']['url'], 'sha256': r['sha256']} for e, r in reports.items()}}
(root / 'snapshot.json').write_text(json.dumps(snapshot, indent=2) + '\n')
PY
docker run --rm -i --network none \
  --mount "type=bind,source=$PWD/data/local/lexicon/staging,target=/app/packages/api/data" \
  --entrypoint python3 deuxmots-wiktapi-pinned:886100d \
  - < scripts/import_lexicon_container.py
```

Staging validates gzip integrity, every source JSON row, input hashes and field counts. Import
uses the actual pinned upstream command and checks SQLite integrity and exact per-edition/language
row parity before naming the completed database. Upstream deletes staged JSONL after import;
original archives remain intact. Existing database targets are never overwritten. Failed imports
leave `.new` for diagnosis; use a fresh staging target for rebuilding. Successful staging is not
rerun into an existing target.

Query directly, without Docker or network:

```sh
python3 scripts/lookup_lexicon.py book
python3 scripts/lookup_lexicon.py maison --language fr --edition fr
```

Start a local-only reference API (port 3001, separate from DeuxMots):

```sh
docker run -d --name deuxmots-reference-local --read-only \
  -p 127.0.0.1:3001:3000 \
  --mount "type=bind,source=$PWD/data/local/lexicon/staging,target=/data,readonly" \
  -e DATA_PATH=/data/reference.db -e PORT=3000 -e HOST=0.0.0.0 \
  --entrypoint node deuxmots-wiktapi-pinned:886100d \
  /app/packages/api/.output/server/index.mjs
curl 'http://127.0.0.1:3001/v1/en/word/book?lang=en'
python3 scripts/wiktapi_enrich.py --base-url http://127.0.0.1:3001 \
  --snapshot data/local/lexicon/snapshot.json
docker stop deuxmots-reference-local
```

The enrichment command defaults to public samples, records evidence and accepts nothing
implicitly. The pinned full-word API omits entry-level POS metadata; the direct SQLite lookup and
original archives retain it for sense review. Stop/start this container independently of the app.
For updates, build a separate database and verify it before replacing any reference service.
