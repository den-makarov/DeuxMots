#!/usr/bin/env python3
"""Verify an opt-in pre-cutover release against the selected CSV baseline and local HTTP API."""
import argparse
from collections import Counter
import json
from pathlib import Path
import sqlite3
import tarfile
from urllib.request import urlopen

from dictionary import ROOT, inventory, load, verify_release


def require(condition, problem):
    if not condition:
        raise ValueError(problem)


def check(db, collection, directory, releases, port):
    sources, baseline = inventory(directory)
    stored, original, revision = load(db, collection)
    require((stored, original) == (sources, baseline), 'Source inventory or baseline changed')
    release = (releases / 'current').read_text().strip()
    folder = releases / release
    envelope = verify_release(folder)
    require(envelope['collection'] == collection and envelope['metrics']['revision'] == revision,
            'Release collection or baseline mismatch')
    data = envelope['data']
    with tarfile.open(folder / 'static.tar') as archive:
        module = archive.extractfile('deuxmots/src/dictionaries.generated.js').read().decode()
        prefix = 'export const dictionaries = '
        require(module.startswith(prefix) and json.loads(module[len(prefix):].rstrip(';\n')) == data,
                'Rollback differs from release')
        for item in archive:
            require(item.isfile() and item.name.startswith('deuxmots/') and '..' not in Path(item.name).parts,
                    'Unexpected rollback member')
            require(archive.extractfile(item).read() == (folder / 'static' / item.name[9:]).read_bytes(),
                    'Rollback file mismatch')

    def get(route):
        with urlopen(f'http://127.0.0.1:{port}/api/v1/{route}', timeout=10) as response:
            result = json.load(response)
        require(all(result[key] == envelope[key] for key in ('schemaVersion', 'release', 'collection')),
                'API release changed')
        return result

    catalog = get('catalog')
    for key in ('groups', 'frenchGroups', 'coverage', 'curriculum'):
        require(baseline[key] == data[key] == catalog[key], 'Catalog changed')
    decisions = {(card, field): json.loads(raw) for card, field, raw in db.execute(
        'SELECT card,field,evidence FROM decisions WHERE collection=?', (collection,))}
    metrics = Counter()
    for lang, groups in [('english', 'groups'), ('french', 'frenchGroups')]:
        require(len(data[lang]) == len(baseline[lang]), 'Card count changed')
        for previous, card in zip(baseline[lang], data[lang]):
            expected = previous.copy()
            details = []
            for field in sorted(field for ref, field in decisions if ref == previous['id']):
                decision = decisions.pop((previous['id'], field))
                require(decision['decision'] == decision['reuse'] == 'accepted', 'Unaccepted change')
                kind = decision.get('detailKind', field)
                metrics[kind] += 1
                if field == 'audio':
                    expected['audio'] = card['audio']
                    path = card['audio']['path']
                    require(Path(path).stem == decision['sha256'] and (folder / 'static' / path).is_file(),
                            'Recording mismatch')
                elif field != 'details':
                    expected[field] = decision['value']
                details.append((kind, decision['scope'], decision['source'], decision['attribution'],
                                decision['license'], decision['value'] if field != 'audio' else 'Pronunciation'))
            require(details == [(d['kind'], d['scope'], d['source'], d['attribution'], d['license'], d['text'])
                                for d in card.get('details', [])], 'Details differ from decisions')
            require(expected == {k: v for k, v in card.items() if k != 'details'}, 'Unexplained card change')
        for group in data[groups]:
            group_id = group['id']
            result = get(f'groups/{group_id}/cards?release={release}')
            require(result['groupId'] == group_id and result['cards'] == [
                c for c in data[lang] if c['groupId'] == group_id], 'API membership, order or content changed')
    require(not decisions, 'Unpublished selections')
    return {'release': release, 'groups': len(data['groups']) + len(data['frenchGroups']),
            'cards': len(data['english']) + len(data['french']), 'publishedFields': dict(metrics)}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--collection', default='samples')
    parser.add_argument('--db', type=Path, default=ROOT / 'data/local/curated.sqlite')
    parser.add_argument('--releases', type=Path, default=ROOT / 'data/local/releases')
    parser.add_argument('--data-dir', type=Path, default=ROOT / 'data/samples')
    parser.add_argument('--port', type=int, default=8001)
    args = parser.parse_args()
    with sqlite3.connect(args.db.resolve().as_uri() + '?mode=ro', uri=True) as database:
        print(json.dumps(check(database, args.collection, args.data_dir, args.releases, args.port), indent=2))
