#!/usr/bin/env python3
"""Run INSIDE the pinned upstream build image; synthetic contract proof, not coverage."""
import json
import os
from pathlib import Path
import resource
import subprocess
import time
from urllib.error import HTTPError, URLError
from urllib.request import urlopen

os.chdir('/app/packages/api')
root = Path('data/jsonl')
root.mkdir(parents=True, exist_ok=True)
for lang in ('en', 'fr'):
    entry = {'word': 'deuxmots-fixture-' + lang, 'lang_code': lang, 'lang': lang, 'pos': 'noun',
             'senses': [{'glosses': ['Synthetic integration fixture; not learner material.']}],
             'sounds': [], 'translations': [], 'forms': []}
    (root / (lang + '.jsonl')).write_text(json.dumps(entry) + '\n')
started = time.monotonic()
subprocess.run(['node', 'scripts/import_data.ts', '--fresh', '--output', 'data/deuxmots-proof.db'], check=True)
metrics = {'fixtureOnly': True, 'editions': ['en', 'fr'], 'rows': 2,
           'importSeconds': round(time.monotonic() - started, 3),
           'importPeakRssKiB': resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss,
           'databaseBytes': sum(p.stat().st_size for p in Path('data').glob('deuxmots-proof.db*'))}
server = subprocess.Popen(['node', '.output/server/index.mjs'], env={**os.environ, 'DATA_PATH': str(Path('data/deuxmots-proof.db').resolve()), 'HOST': '127.0.0.1', 'PORT': '3000'})
try:
    for attempt in range(50):
        try:
            with urlopen('http://127.0.0.1:3000/v1/editions', timeout=1) as response:
                metrics['editionResponse'] = json.load(response)
            break
        except URLError:
            if server.poll() is not None:
                raise RuntimeError('Pinned service exited')
            time.sleep(0.1)
    else:
        raise RuntimeError('Pinned service did not become ready')
    for lang in ('en', 'fr'):
        started = time.monotonic()
        with urlopen(f'http://127.0.0.1:3000/v1/{lang}/word/deuxmots-fixture-{lang}?lang={lang}', timeout=2) as response:
            body = json.load(response)
        assert body['edition'] == lang and len(body['entries']) == 1
        assert body['entries'][0]['senses'][0]['glosses'] == ['Synthetic integration fixture; not learner material.']
        assert 'pos' not in body['entries'][0], 'Adapter must be revisited: upstream schema changed'
        metrics[lang + 'LookupMs'] = round((time.monotonic() - started) * 1000, 3)
    try:
        urlopen('http://127.0.0.1:3000/v1/en/word/absent-fixture?lang=en', timeout=2)
    except HTTPError as error:
        assert error.code == 404
    else:
        raise AssertionError('Missing word should return 404')
finally:
    server.terminate()
    server.wait(timeout=5)
print(json.dumps(metrics, indent=2))
