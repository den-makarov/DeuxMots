#!/usr/bin/env python3
"""Offline curated staging, review and immutable release tools. Samples by default."""
import argparse
import copy
import csv
import hashlib
import io
import json
from pathlib import Path
import re
import shutil
import sqlite3
import tempfile
import tarfile

from build_dictionary import ROOT, EN_FIELDS, FR_FIELDS, build, read_rows, english_unit, with_curriculum


def encoded(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()


def digest(value):
    return hashlib.sha256(value).hexdigest()


def connect(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path)
    db.execute('PRAGMA foreign_keys=ON')
    version = db.execute('PRAGMA user_version').fetchone()[0]
    if version not in (0, 1):
        raise ValueError('Unsupported curated schema')
    db.executescript('''
    CREATE TABLE IF NOT EXISTS collections (id TEXT PRIMARY KEY, inventory TEXT NOT NULL,
      baseline TEXT NOT NULL, revision TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS decisions (collection TEXT NOT NULL REFERENCES collections(id),
      card TEXT NOT NULL, field TEXT NOT NULL, evidence TEXT NOT NULL,
      PRIMARY KEY(collection,card,field));
    CREATE TABLE IF NOT EXISTS decision_history (collection TEXT NOT NULL REFERENCES collections(id),
      evidence TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS canonical (collection TEXT PRIMARY KEY REFERENCES collections(id),
      payload TEXT NOT NULL, revision TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS edits (collection TEXT NOT NULL REFERENCES collections(id), evidence TEXT NOT NULL);
    PRAGMA user_version=1;
    ''')
    return db


def inventory(directory):
    sources, normalized = {}, []
    for lang, filename, required in [('en', 'english-terms.csv', EN_FIELDS), ('fr', 'french-candidates.csv', FR_FIELDS)]:
        path = directory / filename
        raw = path.read_bytes()
        rows = read_rows(path, required)
        if path.read_bytes() != raw:
            raise ValueError('CSV changed during inventory read; freeze edits and retry')
        reader = csv.DictReader(io.StringIO(raw.decode('utf-8-sig'), newline=''))
        original = list(reader)
        sources[lang] = {'filename': filename, 'sha256': digest(raw), 'text': raw.decode('utf-8'),
                         'headers': reader.fieldnames, 'rows': []}
        seen = {}
        for ordinal, (row, cells) in enumerate(zip(rows, original)):
            ref = lang + ':' + row['id']
            if lang == 'en':
                eligible = all(row[k] for k in ('meaning', 'french analogue', 'use example eng'))
                key = (english_unit(row), row['term'].casefold(), row['meaning'].casefold())
            else:
                eligible = bool(row['translation'])
                key = (row['word'].casefold().replace('’', "'"), row['translation'].casefold())
            alias = seen.get(key) if eligible else None
            outcome = 'incomplete' if not eligible else 'duplicate' if alias else 'retained_legacy'
            if eligible and not alias:
                seen[key] = ref
            sources[lang]['rows'].append({'reference': ref, 'ordinal': ordinal, 'cells': cells,
                'sha256': digest(encoded(cells)), 'publication': outcome,
                'linguisticReview': 'unreviewed', 'aliasOf': alias})
        normalized.append(rows)
    payload = build(*normalized)
    return sources, payload


def load(db, collection):
    row = db.execute('SELECT inventory,baseline,revision FROM collections WHERE id=?', (collection,)).fetchone()
    if not row:
        raise ValueError('Collection is not imported')
    return json.loads(row[0]), with_curriculum(json.loads(row[1])), row[2]


def bootstrap(db, collection, directory, sync=False):
    with db:
        db.execute('BEGIN IMMEDIATE')
        return _bootstrap(db, collection, directory, sync)


def _bootstrap(db, collection, directory, sync=False):
    if db.execute('SELECT 1 FROM canonical WHERE collection=?', (collection,)).fetchone():
        raise ValueError('Database is canonical; use editorial commands, not CSV import/sync')
    sources, payload = inventory(directory)
    revision = digest(encoded(sources))
    existing = db.execute('SELECT revision FROM collections WHERE id=?', (collection,)).fetchone()
    if existing and existing[0] != revision:
        if not sync:
            raise ValueError('Inputs changed; run diff, reconcile, then sync explicitly')
        if db.execute('SELECT 1 FROM decisions WHERE collection=?', (collection,)).fetchone():
            raise ValueError('CSV/curation conflict: export both revisions and reconcile; sync will not overwrite decisions')
    with db:
        db.execute('INSERT INTO collections VALUES (?,?,?,?) ON CONFLICT(id) DO UPDATE SET inventory=excluded.inventory, baseline=excluded.baseline, revision=excluded.revision',
                   (collection, encoded(sources).decode(), encoded(payload).decode(), revision))
    return report(db, collection)


def changes(db, collection, directory):
    old, baseline, _ = load(db, collection)
    new, payload = inventory(directory)
    result = {'payloadEqual': baseline == payload}
    for lang in ('en', 'fr'):
        before = {r['reference']: r for r in old[lang]['rows']}
        after = {r['reference']: r for r in new[lang]['rows']}
        result[lang] = {'checksumEqual': old[lang]['sha256'] == new[lang]['sha256'],
            'added': sorted(after.keys() - before.keys()), 'removed': sorted(before.keys() - after.keys()),
            'changed': [k for k in before.keys() & after.keys() if before[k]['sha256'] != after[k]['sha256']],
            'reordered': [k for k in before.keys() & after.keys() if before[k]['ordinal'] != after[k]['ordinal']]}
    return result


FIELDS = {'meaning', 'equivalent', 'example', 'ipa', 'explanationFr', 'details', 'audio'}


def accept(db, collection, path):
    decisions = json.loads(path.read_text())
    batch = isinstance(decisions, list)
    if not batch:
        decisions = [decisions]
    if not decisions or any(not isinstance(item, dict) for item in decisions):
        raise ValueError('Expected a decision or nonempty decision list')
    with db:
        db.execute('BEGIN IMMEDIATE')
        baseline, revision = working(db, collection)
        cards = {c['id']: c for c in baseline['english'] + baseline['french']}
        seen = set()
        for decision in decisions:
            key = (decision.get('card'), decision.get('field'))
            if key in seen:
                raise ValueError('Duplicate card/field decision')
            seen.add(key)
            result = _accept(db, collection, decision, cards, revision)
        return {'acceptedFields': len(seen)} if batch else result


def validate_candidate(db, collection, decision, card):
    run = decision['mergeRun']
    result = db.execute("""SELECT r.data,m.snapshot FROM merge_rows r JOIN merge_runs m ON m.id=r.run
        WHERE r.run=? AND r.card=? AND m.collection=? AND m.revision=? AND m.complete=1""",
        (run, card['id'], collection, decision['baselineRevision'])).fetchone()
    if not result:
        raise ValueError('Missing or stale review run')
    match = next((m for m in json.loads(result[0])['candidates'] if m['id'] == decision.get('candidate')), None)
    field = decision['field']
    if (not match or match.get('entryId') != decision['entry'] or match['sense'] != decision['evidence']['sense']
            or match['edition'] != decision['edition'] or match['relation'] != decision.get('relation')
            or json.loads(result[1]) != decision['evidence']['snapshot']
            or decision.get('previous') != card.get(field, '')):
        raise ValueError('Decision differs from its recorded source candidate or card')
    if field != 'audio' and decision['source'] != match['source']:
        raise ValueError('Incorrect source for candidate')
    if field in ('ipa', 'audio'):
        sounds = decision['evidence']['entry']['sounds']
        if match['relation'] == 'elided_article' or decision.get('sound') not in sounds or not decision.get('dialect'):
            raise ValueError('Require matching whole-form pronunciation and dialect')
        if not decision['sound'].get('audio' if field == 'audio' else 'ipa'):
            raise ValueError('Missing pronunciation evidence')
    if field == 'equivalent' or decision.get('detailKind') == 'translation':
        translation = decision.get('translation')
        entry = decision['evidence']['entry']
        options = entry.get('translations', []) + match['sense'].get('translations', [])
        target = 'fr' if card['id'].startswith('en:') else 'en'
        if (not translation or translation not in options or translation.get('code') != target
                or translation.get('word') != decision['original']):
            raise ValueError('Translation requires a matching target-language source and sense review')
    if field == 'example' or decision.get('detailKind') == 'example':
        if not any(x.get('text') == decision['original'] for x in match['sense'].get('examples', [])):
            raise ValueError('Example does not belong to the selected sense')


def _accept(db, collection, decision, cards, revision):
    required = ('card', 'field', 'value', 'snapshot', 'edition', 'entry', 'sense', 'partOfSpeech',
                'wordForm', 'scope', 'source', 'original', 'reviewer', 'date', 'reason', 'license', 'attribution')
    if any(k not in decision or decision[k] in ('', None) for k in required):
        raise ValueError('Decision is missing alignment, provenance or review evidence')
    evidence = decision.get('evidence', {})
    entry = evidence.get('entry', {})
    sense = evidence.get('sense', {})
    snapshot = evidence.get('snapshot', {})
    if (not entry or not sense or not snapshot or sense not in entry.get('senses', [])
            or decision['entry'] != digest(encoded(entry)) or decision['sense'] != digest(encoded(sense))
            or decision['snapshot'] != digest(encoded(snapshot))):
        raise ValueError('Attach source entry/sense/snapshot evidence with matching SHA-256 fingerprints')
    if (entry.get('pos') != decision['partOfSpeech'] or not entry.get('word')
            or entry.get('lang_code') != decision['card'][:2] or not decision.get('alignmentReason')):
        raise ValueError('POS, language and explicit form/sense alignment evidence required')
    if decision.get('decision') != 'accepted' or decision.get('reuse') != 'accepted':
        raise ValueError('Explicit linguistic and reuse acceptance required')
    if decision.get('baselineRevision') != revision:
        raise ValueError('Decision baseline is stale')
    card = cards.get(decision['card'])
    if not card or decision['wordForm'] != card['prompt']:
        raise ValueError('Decision must align to an existing playable card and exact word form')
    if decision['field'] not in FIELDS or decision['scope'] not in ('primary', 'alternative'):
        raise ValueError('Unsupported selection field or scope')
    if decision['scope'] == 'alternative' and decision['field'] != 'details':
        raise ValueError('Alternative senses may only be explicitly labelled details')
    if not isinstance(decision['value'], str) or not decision['value'].strip():
        raise ValueError('Selected value must be nonempty text')
    if not decision['source'].startswith('https://'):
        raise ValueError('Source must be an HTTPS attribution locator')
    if 'mergeRun' in decision:
        validate_candidate(db, collection, decision, card)
    if decision['field'] == 'audio':
        asset = Path(decision['value'])
        raw = asset.read_bytes()
        if not 0 < len(raw) <= 10 * 1024 * 1024 or not (raw.startswith(b'OggS') or raw.startswith(b'ID3') or raw[:2] in (b'\xff\xfb', b'\xff\xf3', b'\xff\xf2')):
            raise ValueError('Only bounded Ogg/MP3 files with matching signatures are accepted')
        if decision.get('sha256') != digest(raw) or not decision.get('dialect') or not decision.get('creator'):
            raise ValueError('Audio requires checksum, creator and dialect')
        decision['value'] = str(asset.resolve())
    existing = db.execute('SELECT evidence FROM decisions WHERE collection=? AND card=? AND field=?',
                          (collection, decision['card'], decision['field'])).fetchone()
    serialized = encoded(decision).decode()
    if existing and existing[0] != serialized and decision.get('supersedes') != digest(existing[0].encode()):
        raise ValueError('Existing selection requires an explicit supersedes fingerprint')
    if not existing or existing[0] != serialized:
        db.execute('INSERT INTO decision_history VALUES (?,?)', (collection, encoded(decision).decode()))
        db.execute('INSERT INTO decisions VALUES (?,?,?,?) ON CONFLICT(collection,card,field) DO UPDATE SET evidence=excluded.evidence',
                   (collection, decision['card'], decision['field'], encoded(decision).decode()))
    return {'accepted': decision['card'], 'field': decision['field']}


def report(db, collection):
    sources, baseline, revision = load(db, collection)
    baseline, revision = working(db, collection)
    result = {'collection': collection, 'revision': revision, 'coverage': baseline['coverage'], 'languages': {}}
    for lang, key in [('en', 'english'), ('fr', 'french')]:
        rows = sources[lang]['rows']
        result['languages'][lang] = {'rowsAudited': len(rows), 'playable': len(baseline[key]),
            'outcomes': {state: sum(r['publication'] == state for r in rows) for state in ('retained_legacy', 'duplicate', 'incomplete')},
            'acceptedFields': {field: db.execute('SELECT count(*) FROM decisions WHERE collection=? AND card LIKE ? AND field=?', (collection, lang + ':%', field)).fetchone()[0] for field in sorted(FIELDS)},
            'upstreamCoverageMeasured': False}
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='merge_runs'").fetchone():
        for lang, stats in result['languages'].items():
            stats['upstreamCoverageMeasured'] = bool(db.execute(
                'SELECT 1 FROM merge_runs WHERE collection=? AND revision=? AND complete=1',
                (collection, revision)).fetchone())
    result['lexicalRuns'] = []
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='lookups'").fetchone():
        result['lexicalRuns'] = [{'snapshot': r[0], 'status': r[1], 'requests': r[2]} for r in db.execute(
            'SELECT snapshot,status,count(*) FROM lookups WHERE collection=? AND revision=? GROUP BY snapshot,status',
            (collection, load(db, collection)[2]))]
    return result


def publish(db, collection, directory, releases, accepted=()):
    with db:
        db.execute('BEGIN IMMEDIATE')
        return _publish(db, collection, directory, releases, accepted)


def _publish(db, collection, directory, releases, accepted=()):
    if collection != 'samples' and releases.resolve() == (ROOT / 'data/local/releases').resolve():
        raise ValueError('Non-sample publication requires a separate --releases directory')
    if (releases / 'current').exists():
        current = (releases / 'current').read_text().strip()
        if not re.fullmatch('[0-9a-f]{64}', current) or verify_release(releases / current)['collection'] != collection:
            raise ValueError('Use a separate release root for each collection')
    if not db.execute('SELECT 1 FROM canonical WHERE collection=?', (collection,)).fetchone():
        difference = changes(db, collection, directory)
        if not difference['payloadEqual'] or not all(difference[l]['checksumEqual'] for l in ('en', 'fr')):
            raise ValueError('Final synchronization/parity failed: input changed')
    baseline, revision = working(db, collection)
    payload = copy.deepcopy(baseline)
    decisions = [json.loads(r[0]) for r in db.execute('SELECT evidence FROM decisions WHERE collection=? ORDER BY card,field', (collection,))]
    cards = {c['id']: c for c in payload['english'] + payload['french']}
    media = {}
    for d in decisions:
        card = cards[d['card']]
        card.setdefault('details', []).append({'kind': d.get('detailKind', d['field']), 'scope': d['scope'],
            'language': d.get('language', 'en'),
            'text': d['value'] if d['field'] != 'audio' else 'Pronunciation',
            'source': d['source'], 'attribution': d['attribution'], 'license': d['license'],
            'partOfSpeech': d['partOfSpeech'], 'wordForm': d['wordForm']})
        if d['field'] == 'audio':
            raw = Path(d['value']).read_bytes()
            if digest(raw) != d['sha256']:
                raise ValueError('Accepted audio changed')
            name = d['sha256'] + ('.ogg' if raw.startswith(b'OggS') else '.mp3')
            media[name] = raw
            card['audio'] = {'path': 'media/' + name, 'dialect': d['dialect']}
        elif d['field'] != 'details':
            card[d['field']] = d['value']
    identity_decisions = copy.deepcopy(decisions)
    for item in identity_decisions:
        if item['field'] == 'audio':
            item['value'] = item['sha256']
    notices = (ROOT / 'THIRD_PARTY_NOTICES.md').read_text()
    for d in decisions:
        notices += '\n\n' + d['attribution'] + ' — ' + d['license'] + '\n' + d['source']
    return write_release(releases, collection, revision, payload, identity_decisions, media, notices, report(db, collection), accepted)


def check_card_ids(releases, payload, accepted=()):
    """Personal data refers to card IDs, so an ID must keep meaning the same prompt."""
    pointer = releases / 'current'
    if not pointer.exists():
        return
    previous = verify_release(releases / pointer.read_text().strip())['data']
    old, new = ({c['id']: c['prompt'] for c in data['english'] + data['french']} for data in (previous, payload))
    changed = {key for key, prompt in old.items() if new.get(key) != prompt}
    unexpected = sorted(changed - set(accepted))
    if unexpected:
        missing = sum(key not in new for key in unexpected)
        raise ValueError(f'{missing} card IDs disappeared and {len(unexpected) - missing} changed prompt. '
                         f'First affected: {", ".join(unexpected[:10])}. '
                         'Restore them, or name each reviewed ID with --accept-cards')


def write_release(releases, collection, revision, payload, identity_decisions, media, notices, metrics, accepted=()):
    from build_about import app_version, render_about
    check_card_ids(releases, payload, accepted)
    version = app_version()
    about = render_about(version).encode()
    identity = {'about': digest(about), 'collection': collection, 'baseline': revision, 'payload': payload, 'notices': digest(notices.encode()),
                'decisions': identity_decisions, 'schemaVersion': 1,
                'application': {name: digest((ROOT / name).read_bytes()) for name in
                    ('index.html', 'LICENSE', 'style.css', 'favicon.ico', 'apple-touch-icon.png', 'THIRD_PARTY_NOTICES.md',
                     'src/main.js', 'src/app.js', 'src/deck.js', 'src/provider.js', 'scripts/server.py', 'scripts/run.sh', 'scripts/dictionary.py')}}
    release = digest(encoded(identity))
    envelope = {'schemaVersion': 1, 'appVersion': version, 'collection': collection, 'release': release, 'data': payload,
                'metrics': metrics}
    releases.mkdir(parents=True, exist_ok=True)
    target = releases / release
    if not target.exists():
        with tempfile.TemporaryDirectory(dir=releases) as temporary:
            stage = Path(temporary) / release
            stage.mkdir()
            (stage / 'release.json').write_bytes(encoded(envelope))
            static = stage / 'static'
            (static / 'src').mkdir(parents=True)
            for name in ('index.html', 'LICENSE', 'style.css', 'favicon.ico', 'apple-touch-icon.png', 'THIRD_PARTY_NOTICES.md'):
                shutil.copyfile(ROOT / name, static / name)
            (static / 'about.html').write_bytes(about)
            for name in ('main.js', 'app.js', 'deck.js', 'provider.js'):
                shutil.copyfile(ROOT / 'src' / name, static / 'src' / name)
            (static / 'src/dictionaries.generated.js').write_text('export const dictionaries = ' + json.dumps(payload, ensure_ascii=False) + ';\n')
            shutil.copyfile(ROOT / 'scripts/server.py', static / 'server.py')
            shutil.copyfile(ROOT / 'scripts/run.sh', static / 'run.sh')
            (static / 'run.sh').chmod(0o755)
            (static / 'media').mkdir()
            for name, raw in media.items():
                (static / 'media' / name).write_bytes(raw)
            (static / 'release-media.json').write_bytes(encoded(list(media)))
            (static / 'THIRD_PARTY_NOTICES.md').write_text(notices)
            with tarfile.open(stage / 'static.tar', 'w', format=tarfile.USTAR_FORMAT) as archive:
                for item in sorted(static.rglob('*')):
                    if item.is_file():
                        info = archive.gettarinfo(str(item), arcname='deuxmots/' + str(item.relative_to(static)))
                        info.uid = info.gid = info.mtime = 0
                        info.uname = info.gname = ''
                        with item.open('rb') as source:
                            archive.addfile(info, source)
            manifest = {str(p.relative_to(stage)): digest(p.read_bytes()) for p in stage.rglob('*') if p.is_file()}
            (stage / 'manifest.json').write_bytes(encoded(manifest))
            stage.rename(target)
    verify_release(target)
    pointer = releases / 'current.tmp'
    pointer.write_text(release)
    pointer.replace(releases / 'current')
    return {'release': release, 'path': str(target), 'metrics': envelope['metrics']}


def verify_release(path, *, api_only=False):
    manifest = json.loads((path / 'manifest.json').read_text())
    required = {'release.json', 'static/index.html', 'static/src/main.js', 'static/src/app.js',
                'static/src/provider.js', 'static/src/deck.js', 'static/style.css', 'static/THIRD_PARTY_NOTICES.md'}
    if not api_only:
        required.update({'static/src/dictionaries.generated.js', 'static.tar'})
    if not required.issubset(manifest):
        raise ValueError('Incomplete release manifest')
    for name, checksum in manifest.items():
        candidate = (path / name).resolve()
        if not candidate.is_relative_to(path.resolve()) or digest(candidate.read_bytes()) != checksum:
            raise ValueError('Release checksum mismatch')
    result = json.loads((path / 'release.json').read_text())
    if result.get('schemaVersion') != 1 or result.get('release') != path.name:
        raise ValueError('Incompatible release identity/schema')
    return result


def working(db, collection):
    row = db.execute('SELECT payload,revision FROM canonical WHERE collection=?', (collection,)).fetchone()
    if row:
        return with_curriculum(json.loads(row[0])), row[1]
    _, payload, revision = load(db, collection)
    return payload, revision


def edit(db, collection, operation, decision, directory):
    with db:
        db.execute('BEGIN IMMEDIATE')
        return _edit(db, collection, operation, decision, directory)


def _edit(db, collection, operation, decision, directory):
    payload, revision = working(db, collection)
    if decision.get('expectedRevision') != revision:
        raise ValueError('Stale editorial revision')
    if decision.get('decision') != 'accepted' or any(not decision.get(k) for k in ('reviewer', 'date', 'reason')):
        raise ValueError('Explicit editorial decision and reviewer/date/reason required')
    canonical = db.execute('SELECT 1 FROM canonical WHERE collection=?', (collection,)).fetchone()
    if operation == 'cutover':
        if canonical:
            raise ValueError('Already canonical')
        difference = changes(db, collection, directory)
        if not difference['payloadEqual'] or not all(difference[l]['checksumEqual'] for l in ('en', 'fr')):
            raise ValueError('Final synchronization/parity failed')
        # A cutover is explicit operator action, never part of import or publication.
    else:
        if not canonical:
            raise ValueError('CSV remains authoritative; explicit cutover is required')
        groups = payload['groups'] + payload['frenchGroups']
        cards = payload['english'] + payload['french']
        group = next((g for g in groups if g['id'] == decision.get('group')), None)
        card = next((c for c in cards if c['id'] == decision.get('card')), None)
        if operation == 'group-rename':
            if not group or not isinstance(decision.get('title'), str) or not decision['title'].strip():
                raise ValueError('Existing group and nonempty title required')
            group['title'] = decision['title'].strip()
        elif operation == 'membership-move':
            if not card or not group or card['id'][:2] != group['id'][:2]:
                raise ValueError('Existing card and same-language group required')
            old = next(g for g in groups if g['id'] == card['groupId'])
            if old is group:
                raise ValueError('Card is already in this group')
            old['available'] -= 1
            old['total'] -= 1
            group['available'] += 1
            group['total'] += 1
            card['groupId'] = group['id']
        elif operation == 'card-correct':
            values = decision.get('values', {})
            if not card or not values or set(values) - {'prompt', 'meaning', 'equivalent', 'example', 'ipa', 'explanationFr'}:
                raise ValueError('Existing card and supported fields required')
            if any(not isinstance(v, str) or not v.strip() for v in values.values()):
                raise ValueError('Corrections must be nonempty text')
            if db.execute('SELECT 1 FROM decisions WHERE collection=? AND card=?', (collection, card['id'])).fetchone():
                raise ValueError('Card has selected enrichment; reconcile its sense/field decisions before correcting')
            card.update(values)
        elif operation == 'unselect':
            if not card or decision.get('field') not in FIELDS:
                raise ValueError('Existing card and selected field required')
        elif operation == 'card-add':
            new = decision.get('value', {})
            reference = new.get('id', '')
            if not re.fullmatch(r'(en|fr):[1-9][0-9]*', reference):
                raise ValueError('New stable language-scoped numeric reference required')
            sources, _, _ = load(db, collection)
            reserved = {r['reference'] for source in sources.values() for r in source['rows']}
            if reference in reserved or any(c['id'] == reference for c in cards):
                raise ValueError('Reference is already reserved, including suppressed source rows')
            group = next((g for g in groups if g['id'] == new.get('groupId')), None)
            if not group or group['id'][:2] != reference[:2]:
                raise ValueError('Existing same-language group required')
            required = ('prompt', 'meaning', 'equivalent', 'example') if reference.startswith('en:') else ('prompt', 'equivalent')
            if any(not isinstance(new.get(k), str) or not new[k].strip() for k in required):
                raise ValueError('New card is incomplete')
            allowed = {'id', 'groupId', 'prompt', 'meaning', 'equivalent', 'example', 'ipa', 'explanationFr', 'chapter'}
            if set(new) - allowed or any(not isinstance(v, str) for v in new.values()):
                raise ValueError('Unsupported new-card fields')
            language = 'english' if reference.startswith('en:') else 'french'
            payload[language].append(new)
            group['available'] += 1
            group['total'] += 1
            payload['coverage'][language]['available'] += 1
            payload['coverage'][language]['total'] += 1
    next_revision = digest(encoded({'payload': payload, 'previous': revision, 'decision': decision, 'operation': operation}))
    with db:
        if operation == 'unselect':
            db.execute('DELETE FROM decisions WHERE collection=? AND card=? AND field=?', (collection, decision['card'], decision['field']))
        db.execute('INSERT INTO canonical VALUES (?,?,?) ON CONFLICT(collection) DO UPDATE SET payload=excluded.payload, revision=excluded.revision',
                   (collection, encoded(payload).decode(), next_revision))
        db.execute('INSERT INTO edits VALUES (?,?)', (collection, encoded({'operation': operation, **decision, 'revision': next_revision}).decode()))
    return {'revision': next_revision, 'operation': operation}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['import', 'diff', 'sync', 'audit', 'accept', 'publish', 'export', 'cutover', 'card-add', 'card-correct', 'group-rename', 'membership-move', 'unselect'])
    parser.add_argument('--collection', default='samples')
    parser.add_argument('--data-dir', type=Path, default=ROOT / 'data/samples')
    parser.add_argument('--db', type=Path, default=ROOT / 'data/local/curated.sqlite')
    parser.add_argument('--releases', type=Path, default=ROOT / 'data/local/releases')
    parser.add_argument('--file', type=Path)
    parser.add_argument('--accept-cards', nargs='*', default=[], metavar='ID',
                        help='Card IDs reviewed for removal or a changed prompt when publishing')
    args = parser.parse_args()
    try:
        if not re.fullmatch('[a-zA-Z0-9_-]+', args.collection):
            raise ValueError('Collection must be a simple identifier')
        if args.collection == 'samples' and args.data_dir.resolve() != (ROOT / 'data/samples').resolve():
            raise ValueError('Non-sample inputs require an explicit distinct --collection')
        with connect(args.db) as db:
            if args.command in ('import', 'sync'):
                result = bootstrap(db, args.collection, args.data_dir, args.command == 'sync')
            elif args.command == 'diff':
                result = changes(db, args.collection, args.data_dir)
            elif args.command == 'audit':
                result = report(db, args.collection)
            elif args.command == 'accept':
                if not args.file:
                    raise ValueError('--file decision.json required')
                result = accept(db, args.collection, args.file)
            elif args.command in ('cutover', 'card-add', 'card-correct', 'group-rename', 'membership-move', 'unselect'):
                if not args.file:
                    raise ValueError('--file editorial-decision.json required')
                result = edit(db, args.collection, args.command, json.loads(args.file.read_text()), args.data_dir)
            elif args.command == 'publish':
                result = publish(db, args.collection, args.data_dir, args.releases, args.accept_cards)
            else:
                if not args.file:
                    raise ValueError('--file NEW_DIRECTORY required')
                sources, payload, revision = load(db, args.collection)
                args.file.mkdir(parents=True, exist_ok=False)
                for source in sources.values():
                    (args.file / source['filename']).write_bytes(source['text'].encode('utf-8'))
                (args.file / 'working.json').write_bytes(encoded({'payload': working(db, args.collection)[0], 'revision': working(db, args.collection)[1]}))
                (args.file / 'inventory.json').write_bytes(encoded({'collection': args.collection, 'sources': sources, 'baseline': payload, 'revision': revision}))
                (args.file / 'edits.json').write_bytes(encoded([json.loads(r[0]) for r in db.execute('SELECT evidence FROM edits WHERE collection=?', (args.collection,))]))
                (args.file / 'decisions.json').write_bytes(encoded([json.loads(r[0]) for r in db.execute('SELECT evidence FROM decisions WHERE collection=?', (args.collection,))]))
                result = {'exported': str(args.file)}
        print(json.dumps(result, indent=2, ensure_ascii=False))
    except (OSError, ValueError, sqlite3.Error) as error:
        parser.exit(1, f'Dictionary operation failed: {error}\n')


if __name__ == '__main__':
    main()
