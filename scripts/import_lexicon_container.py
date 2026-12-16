#!/usr/bin/env python3
"""Execute inside the pinned build image with a dedicated /app/packages/api/data mount."""
import json
import os
from pathlib import Path
import resource
import sqlite3
import subprocess
import time

os.chdir('/app/packages/api')
files = sorted(p.name for p in Path('data/jsonl').glob('*.jsonl'))
if files != ['en.jsonl', 'fr.jsonl']:
    raise ValueError('Staging must contain exactly en.jsonl and fr.jsonl')
if Path('data/reference.db').exists() or Path('data/reference.db.new').exists():
    raise ValueError('Use an empty staging database target; never overwrite a live reference database')
started = time.monotonic()
expected_path = Path('data/expected-counts.json')
expected = json.loads(expected_path.read_text()) if expected_path.exists() else None
subprocess.run(['node', 'scripts/import_data.ts', '--fresh', '--output', 'data/reference.db.new'], check=True)
with sqlite3.connect('file:data/reference.db.new?mode=ro', uri=True) as db:
    assert db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
    counts = [dict(zip(('edition', 'language', 'entries', 'distinctWords'), row)) for row in db.execute(
        'SELECT edition,lang_code,count(*),count(DISTINCT word) FROM entries GROUP BY edition,lang_code')]
    assert {row['edition'] for row in counts} == {'en', 'fr'}
    assert {row['language'] for row in counts} <= {'en', 'fr'}
    if expected is not None:
        actual = {row['edition'] + ':' + row['language']: row['entries'] for row in counts}
        if actual != expected:
            raise ValueError(f'Imported counts differ from validated source: {actual} != {expected}')
report = {'elapsedSeconds': round(time.monotonic() - started, 3),
          'peakRssMiB': round(resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss / 1024, 2),
          'databaseBytes': Path('data/reference.db.new').stat().st_size, 'counts': counts,
          'integrityCheck': 'ok'}
Path('data/reference.db.new').rename('data/reference.db')
Path('data/import-report.json').write_text(json.dumps(report, indent=2)+'\n')
print(json.dumps(report, indent=2), flush=True)
