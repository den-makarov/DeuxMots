#!/usr/bin/env python3
"""Explicit, resumable reference lookups. Never promotes candidates to learning content."""
import argparse
import json
from pathlib import Path
import socket
import time
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit
from urllib.request import urlopen

from dictionary import ROOT, connect, digest, encoded, load

PIN = '886100d7fbddb1af4e50f5df414ed04f6522c7e7'


def lookup(url):
    for attempt in range(3):
        try:
            with urlopen(url, timeout=10) as response:
                raw = response.read(4 * 1024 * 1024 + 1)
            if len(raw) > 4 * 1024 * 1024:
                return 'invalid', {'error': 'Response exceeds limit'}
            body = json.loads(raw)
            if not isinstance(body, dict) or not isinstance(body.get('entries'), list):
                return 'invalid', {'error': 'Unexpected pinned response schema'}
            if any(not isinstance(e, dict) or not isinstance(e.get('senses'), list) for e in body['entries']):
                return 'invalid', {'error': 'Unexpected entry schema'}
            return ('found' if body['entries'] else 'missing'), body
        except HTTPError as error:
            if error.code == 404:
                return 'missing', {'status': 404}
            if error.code < 500:
                return 'invalid', {'status': error.code}
        except (URLError, TimeoutError, socket.timeout):
            pass
        except (ValueError, UnicodeError):
            return 'invalid', {'error': 'Invalid JSON'}
        if attempt < 2:
            time.sleep(0.25 * (attempt + 1))
    return 'failed', {'error': 'Transport or server failure after three attempts'}


def enrich(db, collection, base_url, snapshot):
    parsed = urlsplit(base_url)
    if parsed.scheme not in ('http', 'https') or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError('Use a self-hosted service base URL without credentials/query/fragment')
    if parsed.hostname in ('wiktapi.dev', 'www.wiktapi.dev', 'api.wiktapi.dev'):
        raise ValueError('Use the self-hosted service, not the public API')
    if snapshot.get('codeRevision') != PIN or snapshot.get('schemaVersion') != 4:
        raise ValueError('Snapshot must identify the verified pinned code/schema')
    dumps = snapshot.get('dumps', {})
    if set(dumps) != {'en', 'fr'} or any(len(v.get('sha256', '')) != 64 or not v.get('source') for v in dumps.values()):
        raise ValueError('Snapshot must identify both edition source dumps and SHA-256 checksums')
    snapshot_id = digest(encoded(snapshot))
    sources, _, revision = load(db, collection)
    db.executescript('''CREATE TABLE IF NOT EXISTS lookups (
      collection TEXT NOT NULL REFERENCES collections(id), revision TEXT NOT NULL,
      snapshot TEXT NOT NULL, card TEXT NOT NULL, edition TEXT NOT NULL,
      status TEXT NOT NULL, evidence TEXT NOT NULL,
      PRIMARY KEY(collection,revision,snapshot,card,edition));''')
    counts = {'found': 0, 'missing': 0, 'failed': 0, 'invalid': 0}
    for lang in ('en', 'fr'):
        for row in sources[lang]['rows']:
            word = row['cells']['term' if lang == 'en' else 'word'].strip()
            for edition in (('en',) if lang == 'en' else ('en', 'fr')):
                key = (collection, revision, snapshot_id, row['reference'], edition)
                old = db.execute('SELECT status FROM lookups WHERE collection=? AND revision=? AND snapshot=? AND card=? AND edition=?', key).fetchone()
                if old and old[0] in ('found', 'missing', 'invalid'):
                    counts[old[0]] += 1
                    continue
                url = f'{base_url.rstrip("/")}/v1/{edition}/word/{quote(word, safe="")}?lang={lang}'
                status, response = lookup(url)
                evidence = {'snapshot': snapshot, 'request': url, 'response': response,
                            'fingerprint': digest(encoded(response)), 'review': 'unreviewed',
                            'alignment': 'requires POS/form/sense sidecar; endpoint omits entry metadata'}
                with db:
                    db.execute('INSERT OR REPLACE INTO lookups VALUES (?,?,?,?,?,?,?)', key + (status, encoded(evidence).decode()))
                counts[status] += 1
                print(json.dumps({'processed': sum(counts.values()), **counts}), flush=True)
    return {'collection': collection, 'snapshot': snapshot_id, 'lookupCounts': counts,
            'accepted': 0, 'note': 'Raw lookup matches are not accepted enrichment; review required.'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--db', type=Path, default=ROOT / 'data/local/curated.sqlite')
    parser.add_argument('--collection', default='samples')
    parser.add_argument('--base-url', required=True)
    parser.add_argument('--snapshot', required=True, type=Path)
    args = parser.parse_args()
    try:
        with connect(args.db) as db:
            result = enrich(db, args.collection, args.base_url, json.loads(args.snapshot.read_text()))
        print(json.dumps(result, indent=2))
    except (OSError, ValueError) as error:
        parser.exit(1, f'Enrichment failed: {error}\n')


if __name__ == '__main__':
    main()
