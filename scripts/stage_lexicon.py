#!/usr/bin/env python3
"""Validate real Kaikki downloads and stage English/French entries for pinned WiktApi."""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import resource
import shutil
import sys
import time

SOURCES = {
    'en': {'url': 'https://kaikki.org/dictionary/raw-wiktextract-data.jsonl.gz',
           'bytes': 3082476978, 'etag': '"6ae50298-b7baddb2"'},
    'fr': {'url': 'https://kaikki.org/dictionary/downloads/fr/fr-extract.jsonl.gz',
           'bytes': 736596796, 'etag': '"6ae50331-2be7933c"'},
}


def sha256(path):
    checksum = hashlib.sha256()
    with path.open('rb') as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b''):
            checksum.update(chunk)
    return checksum.hexdigest()


def stage(root, edition):
    started = time.monotonic()
    downloaded = root / 'downloads' / (edition + '.jsonl.gz')
    if not downloaded.exists():
        partial = downloaded.with_suffix('.gz.part')
        if partial.stat().st_size != SOURCES[edition]['bytes']:
            raise ValueError('Download incomplete or source snapshot changed')
        partial.rename(downloaded)
    if downloaded.stat().st_size != SOURCES[edition]['bytes']:
        raise ValueError('Unexpected source size; verify source manifest before changing it')
    checksum = sha256(downloaded)
    target = root / 'staging' / 'jsonl' / (edition + '.jsonl')
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        raise ValueError('Staged file already exists; use a separate staging directory')
    temporary = target.with_suffix('.jsonl.part')
    counts = {lang: {'entries': 0, 'senses': 0, 'entriesWithExamples': 0, 'examples': 0,
                    'entriesWithIPA': 0, 'entriesWithAudioLinks': 0, 'entriesWithForms': 0,
                    'entriesWithTranslations': 0} for lang in ('en', 'fr')}
    scanned = 0
    staged_hash = hashlib.sha256()
    with gzip.open(downloaded, 'rb') as source, temporary.open('wb') as output:
        while True:
            line = source.readline(64 * 1024 * 1024)
            if not line:
                break
            if not line.endswith(b'\n') and len(line) == 64 * 1024 * 1024:
                raise ValueError('Source record exceeds 64 MiB bound')
            entry = json.loads(line)
            scanned += 1
            language = entry.get('lang_code')
            if language in counts:
                if not entry.get('word') or not isinstance(entry.get('senses', []), list):
                    raise ValueError('Invalid selected lexical entry')
                output.write(line)
                staged_hash.update(line)
                count = counts[language]
                senses = entry.get('senses', [])
                sounds = entry.get('sounds', [])
                examples = sum(len(sense.get('examples', [])) for sense in senses)
                count['entries'] += 1
                count['senses'] += len(senses)
                count['examples'] += examples
                count['entriesWithExamples'] += bool(examples)
                count['entriesWithIPA'] += any(sound.get('ipa') for sound in sounds)
                count['entriesWithAudioLinks'] += any(sound.get('ogg_url') or sound.get('mp3_url') or sound.get('audio') for sound in sounds)
                count['entriesWithForms'] += bool(entry.get('forms'))
                count['entriesWithTranslations'] += bool(entry.get('translations'))
            if scanned % 100000 == 0:
                if shutil.disk_usage(root).free < 20 * 1024 ** 3:
                    raise RuntimeError('Stopped to preserve 20 GiB free disk reserve')
                print(json.dumps({'edition': edition, 'scanned': scanned, 'selected': sum(c['entries'] for c in counts.values())}), flush=True)
    temporary.rename(target)
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    report = {'edition': edition, 'source': SOURCES[edition], 'sha256': checksum,
              'scannedEntries': scanned, 'wordLanguages': counts,
              'stagedBytes': target.stat().st_size, 'stagedSha256': staged_hash.hexdigest(),
              'elapsedSeconds': round(time.monotonic() - started, 2),
              'peakRssMiB': round(rss / (1024 ** 2 if sys.platform == 'darwin' else 1024), 2),
              'review': 'unreviewed reference data; not automatically published learning cards'}
    (root / (edition + '-source-report.json')).write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report, indent=2), flush=True)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path('data/local/lexicon'))
    parser.add_argument('--edition', choices=('en', 'fr'), required=True)
    args = parser.parse_args()
    stage(args.root, args.edition)


if __name__ == '__main__':
    main()
