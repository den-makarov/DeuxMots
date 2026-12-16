#!/usr/bin/env python3
"""Build a private, reproducible lexical review queue; never infer acceptance."""
import argparse
import json
from pathlib import Path
import re
import sqlite3
from urllib.parse import quote

from dictionary import FIELDS, connect, digest, encoded, load, working, ROOT

PIN = json.loads((ROOT / 'config/wiktapi.lock.json').read_text())['revision']


def words(text):
    return set(re.findall(r"[^\W\d_]+", text.casefold(), re.UNICODE)) - {
        'a', 'an', 'the', 'to', 'of', 'in', 'on', 'and', 'or', 'is', 'be', 'that', 'with',
        'le', 'la', 'les', 'un', 'une', 'de', 'des', 'du', 'et', 'en'}


def initialize(db):
    db.executescript('''
    CREATE TABLE IF NOT EXISTS merge_runs (
      id TEXT PRIMARY KEY, collection TEXT NOT NULL REFERENCES collections(id), revision TEXT NOT NULL,
      snapshot TEXT NOT NULL, complete INTEGER NOT NULL DEFAULT 0);
    CREATE TABLE IF NOT EXISTS merge_entries (
      fingerprint TEXT PRIMARY KEY, evidence TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS merge_rows (
      run TEXT NOT NULL REFERENCES merge_runs(id), card TEXT NOT NULL, data TEXT NOT NULL,
      PRIMARY KEY(run,card));
    CREATE TABLE IF NOT EXISTS merge_outcomes (
      run TEXT NOT NULL REFERENCES merge_runs(id), card TEXT NOT NULL, field TEXT NOT NULL,
      decision TEXT NOT NULL, PRIMARY KEY(run,card,field));
    ''')


def forms(prompt, lang):
    yield prompt, 'exact'
    normalized = prompt.replace('’', "'").lower()
    if normalized != prompt:
        yield normalized, 'case_or_apostrophe'
    if lang == 'fr' and normalized.startswith("l'") and len(normalized) > 2:
        yield normalized[2:], 'elided_article'


def candidates(db, lexicon, prompt, lang, context, relation):
    result = []
    for row in lexicon.execute('SELECT edition,word,lang_code,pos,senses,sounds,translations,forms FROM entries WHERE word=? AND lang_code=? ORDER BY edition,id', (prompt, lang)):
        entry = dict(zip(('edition', 'word', 'lang_code', 'pos', 'senses', 'sounds', 'translations', 'forms'), row))
        for field in ('senses', 'sounds', 'translations', 'forms'):
            entry[field] = json.loads(entry[field] or '[]')
        entry_id = digest(encoded(entry))
        db.execute('INSERT OR IGNORE INTO merge_entries VALUES (?,?)', (entry_id, encoded(entry).decode()))
        sounds = entry['sounds']
        available = {'ipa': any(s.get('ipa') for s in sounds),
                     'audio': any(s.get('audio') or s.get('ogg_url') or s.get('mp3_url') for s in sounds),
                     'forms': bool(entry['forms']), 'translations': bool(entry['translations'])}
        for sense in entry['senses']:
            gloss = ' '.join(sense.get('glosses', []))
            tokens = words(gloss)
            overlap = len(tokens & words(context)) / max(1, len(tokens | words(context)))
            result.append({'id': digest(encoded([entry_id, sense])), 'entryId': entry_id, 'sense': sense,
                           'form': prompt, 'relation': relation, 'edition': entry['edition'],
                           'pos': entry['pos'], 'available': available,
                           'score': round(overlap, 4), 'alignment': 'unreviewed',
                           'source': f'https://{entry["edition"]}.wiktionary.org/wiki/{quote(prompt, safe="")}'})
    # Score is a review aid only, never an acceptance threshold.
    return sorted(result, key=lambda item: (-item['score'], item['id']))


def prepare(db, collection, lexicon_path, snapshot):
    initialize(db)
    sources, _, source_revision = load(db, collection)
    payload, revision = working(db, collection)
    if revision != source_revision:
        raise ValueError('Prepare is a pre-cutover workflow; reconcile canonical edits first')
    if snapshot.get('codeRevision') != PIN or snapshot.get('schemaVersion') != 4 or set(snapshot.get('dumps', {})) != {'en', 'fr'}:
        raise ValueError('Expected a versioned two-edition lexical snapshot')
    if any(not re.fullmatch('[a-f0-9]{64}', d.get('sha256', '')) or not d.get('source') for d in snapshot['dumps'].values()):
        raise ValueError('Snapshot requires source SHA-256 checksums')
    run = digest(encoded({'collection': collection, 'revision': revision, 'snapshot': snapshot, 'matcherVersion': 2}))
    with db:
        db.execute('INSERT OR IGNORE INTO merge_runs VALUES (?,?,?,?,0)', (run, collection, revision, encoded(snapshot).decode()))
    cards = {c['id']: c for c in payload['english'] + payload['french']}
    with sqlite3.connect(lexicon_path.resolve().as_uri() + '?mode=ro', uri=True) as lexicon:
        if lexicon.execute('PRAGMA user_version').fetchone()[0] != 4:
            raise ValueError('Unexpected reference database schema')
        for lang in ('en', 'fr'):
            for row in sources[lang]['rows']:
                ref = row['reference']
                if db.execute('SELECT 1 FROM merge_rows WHERE run=? AND card=?', (run, ref)).fetchone():
                    continue
                cells = row['cells']
                prompt = cells['term' if lang == 'en' else 'word'].strip()
                card = cards.get(ref)
                context = ' '.join(str(v) for k, v in (card or cells).items() if k not in ('id', 'groupId', 'prompt', 'ipa', 'dictionaryUrl'))
                matches = [item for form, relation in forms(prompt, lang)
                           for item in candidates(db, lexicon, form, lang, context, relation)]
                record = {'card': ref, 'publication': row['publication'], 'aliasOf': row['aliasOf'],
                          'ordinal': row['ordinal'], 'original': cells, 'current': card,
                          'candidates': matches, 'lookup': 'found' if matches else 'missing',
                          'review': 'retained content; enrichment pending alignment'}
                with db:
                    db.execute('INSERT INTO merge_rows VALUES (?,?,?)', (run, ref, encoded(record).decode()))
    with db:
        db.execute('UPDATE merge_runs SET complete=1 WHERE id=?', (run,))
    return summary(db, run)


def summary(db, run):
    meta = db.execute('SELECT collection,revision,complete FROM merge_runs WHERE id=?', (run,)).fetchone()
    if not meta:
        raise ValueError('Unknown merge run')
    result = {'run': run, 'collection': meta[0], 'revision': meta[1], 'complete': bool(meta[2]), 'languages': {}}
    for lang in ('en', 'fr'):
        counts = {'rows': 0, 'playable': 0, 'withCandidates': 0, 'exact': 0, 'withExamples': 0, 'withIPA': 0,
                  'withAudioReferences': 0, 'withTranslations': 0, 'withForms': 0}
        for (raw,) in db.execute('SELECT data FROM merge_rows WHERE run=? AND card LIKE ?', (run, lang + ':%')):
            row = json.loads(raw)
            matches = row['candidates']
            if matches and 'relation' not in matches[0]:
                raise ValueError('Legacy review queue. Run prepare to index current candidates.')
            counts['rows'] += 1
            counts['playable'] += bool(row['current'])
            counts['withCandidates'] += bool(matches)
            counts['exact'] += any(m['relation'] == 'exact' for m in matches)
            counts['withExamples'] += any(m['sense'].get('examples') for m in matches)
            counts['withIPA'] += any(m['available']['ipa'] for m in matches)
            counts['withAudioReferences'] += any(m['available']['audio'] for m in matches)
            counts['withTranslations'] += any(m['available']['translations'] or m['sense'].get('translations') for m in matches)
            counts['withForms'] += any(m['available']['forms'] for m in matches)
        counts['outcomes'] = {}
        accepted = {(card, field) for card, field in db.execute(
            'SELECT card,field FROM decisions WHERE collection=? AND card LIKE ?', (meta[0], lang + ':%'))}
        for card, field, raw in db.execute('SELECT card,field,decision FROM merge_outcomes WHERE run=? AND card LIKE ?', (run, lang + ':%')):
            state = 'accepted' if (card, field) in accepted else json.loads(raw)['outcome']
            totals = counts['outcomes'].setdefault(field, {})
            totals[state] = totals.get(state, 0) + 1
        result['languages'][lang] = counts
    result['note'] = 'Candidate availability is not alignment, acceptance, or downloaded audio coverage.'
    return result


def retain(db, run, reviewer, date, reason):
    if not all((reviewer, date, reason)):
        raise ValueError('Reviewer, date and reason required')
    meta = db.execute('SELECT collection,revision,complete FROM merge_runs WHERE id=?', (run,)).fetchone()
    if not meta or not meta[2] or working(db, meta[0])[1] != meta[1]:
        raise ValueError('Run is incomplete or stale')
    with db:
        for card, raw in db.execute('SELECT card,data FROM merge_rows WHERE run=?', (run,)):
            row = json.loads(raw)
            for field in sorted(FIELDS):
                if field == 'explanationFr' and card.startswith('en:'):
                    continue
                if not row['current']:
                    outcome = row['publication']
                elif row['current'].get(field):
                    outcome = 'retained_existing'
                else:
                    outcome = 'pending_review' if row['candidates'] else 'missing'
                decision = {'outcome': outcome,
                            'reviewer': reviewer, 'date': date, 'reason': reason, 'linguisticReview': 'unreviewed'}
                db.execute('INSERT OR IGNORE INTO merge_outcomes VALUES (?,?,?,?)', (run, card, field, encoded(decision).decode()))
    return summary(db, run)


def draft(db, run, card, candidate_id, field):
    meta = db.execute('SELECT collection,revision,snapshot FROM merge_runs WHERE id=?', (run,)).fetchone()
    if not meta or working(db, meta[0])[1] != meta[1]:
        raise ValueError('Unknown or stale merge run')
    row = db.execute('SELECT data FROM merge_rows WHERE run=? AND card=?', (run, card)).fetchone()
    if not row:
        raise ValueError('Unknown card')
    record = json.loads(row[0])
    if not record['current']:
        raise ValueError('Incomplete/duplicate source rows cannot be promoted by enrichment')
    candidate = next((m for m in record['candidates'] if m['id'] == candidate_id), None)
    if not candidate or 'entryId' not in candidate:
        raise ValueError('Unknown sense candidate')
    entry = json.loads(db.execute('SELECT evidence FROM merge_entries WHERE fingerprint=?',
                                  (candidate['entryId'],)).fetchone()[0])
    sense = candidate['sense']
    snapshot = json.loads(meta[2])
    return {'card': card, 'field': field, 'value': '', 'previous': record['current'].get(field, ''), 'original': '', 'relation': candidate['relation'],
            'baselineRevision': meta[1], 'decision': 'pending', 'reuse': 'pending',
            'reviewer': '', 'date': '', 'reason': '', 'alignmentReason': '',
            'edition': entry['edition'], 'partOfSpeech': entry['pos'], 'wordForm': record['current']['prompt'],
            'scope': 'primary', 'source': candidate['source'], 'license': '', 'attribution': '',
            'entry': digest(encoded(entry)), 'sense': digest(encoded(sense)), 'snapshot': digest(encoded(snapshot)),
            'evidence': {'entry': entry, 'sense': sense, 'snapshot': snapshot}, 'mergeRun': run,
            'candidate': candidate_id}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=('prepare', 'report', 'inspect', 'draft', 'retain'))
    parser.add_argument('--db', type=Path, default=Path('data/local/curated.sqlite'))
    parser.add_argument('--collection', default='samples')
    parser.add_argument('--lexicon', type=Path, default=Path('data/local/lexicon/staging/reference.db'))
    parser.add_argument('--snapshot', type=Path, default=Path('data/local/lexicon/snapshot.json'))
    parser.add_argument('--run')
    parser.add_argument('--card')
    parser.add_argument('--candidate')
    parser.add_argument('--field', choices=FIELDS)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--reviewer')
    parser.add_argument('--date')
    parser.add_argument('--reason')
    args = parser.parse_args()
    try:
        with connect(args.db) as db:
            initialize(db)
            if args.command != 'prepare' and not db.execute(
                    'SELECT 1 FROM merge_runs WHERE id=? AND collection=? AND complete=1',
                    (args.run, args.collection)).fetchone():
                raise ValueError('Specify a complete run belonging to the selected collection')
            if args.command == 'prepare':
                result = prepare(db, args.collection, args.lexicon, json.loads(args.snapshot.read_text()))
            elif args.command == 'report':
                result = summary(db, args.run)
            elif args.command == 'retain':
                result = retain(db, args.run, args.reviewer, args.date, args.reason)
            elif args.command == 'draft':
                if not args.field:
                    raise ValueError('--field required')
                result = draft(db, args.run, args.card, args.candidate, args.field)
            else:
                row = db.execute('SELECT data FROM merge_rows WHERE run=? AND card=?', (args.run, args.card)).fetchone()
                if not row:
                    raise ValueError('Unknown card or run')
                result = json.loads(row[0])
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n')
        else:
            print(json.dumps(result, ensure_ascii=False, indent=2))
    except (OSError, ValueError, sqlite3.Error) as error:
        parser.exit(1, f'Merge failed: {error}\n')


if __name__ == '__main__':
    main()
