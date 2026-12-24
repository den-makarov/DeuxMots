"""Private, resumable editorial queue. Never change the dictionary or the preview."""
import argparse
from collections import Counter
import hashlib
import json
import sqlite3
import sys
import time
import uuid

from review_preview import LEVELS, ROOT, attach_review, require

PRIVATE = ROOT / 'data/private'
FOLDER = PRIVATE / 'level-enrichment'
DB = FOLDER / 'verification/progress.sqlite'
LEASE = 1800
UNCONFIRMED = 'AI-suggested, needs confirmation'


def fingerprint():
    digest = hashlib.sha256()
    files = [PRIVATE / f'{level}.csv' for level in LEVELS]
    for path in files + [FOLDER / name for name in ('context.jsonl', 'ledger.jsonl', 'local-review.jsonl')]:
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def records():
    preview = dict(groups=[], english=[], coverage={})
    attach_review(preview, PRIVATE)
    tasks = {card['id']: card['batch'] for card in preview['english']}
    with (FOLDER / 'context.jsonl').open() as stream:
        for line in stream:
            draft = json.loads(line)
            key = f"en:{draft['level']}:{draft['id']}"
            yield key, draft['level'], tasks.pop(key), line
    require(not tasks, 'Missing contextual drafts')


def initialize(db, revision, rows):
    db.execute('CREATE TABLE snapshot (revision TEXT)')
    db.execute('INSERT INTO snapshot VALUES (?)', (revision,))
    db.execute('''CREATE TABLE jobs (
        id TEXT PRIMARY KEY, level TEXT, batch TEXT, draft TEXT,
        worker TEXT, token TEXT UNIQUE, expires INTEGER, outcome TEXT, review TEXT, saved INTEGER
    )''')
    db.executemany('INSERT INTO jobs(id,level,batch,draft) VALUES (?,?,?,?)', rows)
    require(db.execute('SELECT count(*) FROM jobs').fetchone()[0], 'Empty queue')


def claim(db, worker, level, now):
    # BEGIN IMMEDIATE in the caller serializes selection and assignment across processes.
    row = db.execute('''SELECT * FROM jobs WHERE outcome IS NULL AND worker=?
                        ORDER BY expires DESC LIMIT 1''', (worker,)).fetchone()
    if row:
        require(not level or row['level'] == level, 'Resume outstanding work without --level first')
    else:
        row = db.execute('''SELECT * FROM jobs WHERE outcome IS NULL AND
            (expires IS NULL OR expires<=?) AND (? IS NULL OR level=?)
            ORDER BY rowid LIMIT 1''', (now, level, level)).fetchone()
    if not row:
        return {'available': False}
    token = row['token'] if row['worker'] == worker else uuid.uuid4().hex
    db.execute('UPDATE jobs SET worker=?, token=?, expires=? WHERE id=?',
               (worker, token, now + LEASE, row['id']))
    return dict(id=row['id'], batch=row['batch'], worker=worker, token=token,
                draft=json.loads(row['draft']))


def filled(value):
    return isinstance(value, str) and bool(value.strip())


def validate(draft, senses):
    expected = [dict(draft['values'], pos=draft['pos'])] + draft['alternatives']
    require(isinstance(senses, list) and len(senses) == len(expected), 'Review every sense in order')
    outcome = 'verified'
    for source, review in zip(expected, senses):
        require(isinstance(review, dict) and filled(review.get('evidence')), 'Cite evidence for each sense')
        fields = set(source) - {'evidence'}
        require(set(review) == fields | {'evidence'}, 'Review every field exactly once')
        for field in fields:
            decision = review[field]
            if decision == 'ok':
                require(filled(source[field]), f'Cannot verify blank {field}')
                continue
            require(isinstance(decision, dict) and filled(decision.get('reason')), f'Explain {field}')
            if set(decision) == {'reason', 'propose'}:
                require(filled(decision['propose']) and decision['propose'].strip() != source[field].strip(),
                        f'Expected a new value for {field}')
                if outcome == 'verified':
                    outcome = 'correction'
            else:
                require(set(decision) == {'reason', 'next'} and filled(decision['next']),
                        f'Give a follow-up action for {field}')
                outcome = 'unresolved'
    return outcome


def save(db, result, now):
    row = db.execute('SELECT * FROM jobs WHERE id=?', (result['id'],)).fetchone()
    require(row and row['token'] and row['token'] == result['token'] and
            row['worker'] == result['worker'] and not row['outcome'], 'Invalid or superseded claim')
    outcome = validate(json.loads(row['draft']), result['senses'])
    db.execute('UPDATE jobs SET outcome=?, review=?, saved=?, token=NULL, expires=NULL WHERE id=?',
               (outcome, json.dumps(result['senses'], ensure_ascii=False), now, row['id']))
    return dict(id=row['id'], outcome=outcome)


def prepare_checks(db):
    # A separate table keeps first-review decisions intact.
    db.execute('''CREATE TABLE IF NOT EXISTS checks (
        id TEXT PRIMARY KEY REFERENCES jobs(id), worker TEXT, token TEXT UNIQUE, expires INTEGER,
        outcome TEXT, result TEXT, saved INTEGER, history TEXT NOT NULL DEFAULT '[]'
    )''')


def claim_check(db, worker, level, now, key=None):
    """Claim a reviewed record for source checking. key reopens one, for example after a user answer."""
    query = '''SELECT j.id, j.level, j.batch, j.draft, j.review, c.worker, c.token, c.expires, c.result
               FROM jobs j LEFT JOIN checks c ON c.id=j.id WHERE j.outcome IS NOT NULL AND '''
    row = db.execute(query + 'c.token IS NOT NULL AND c.worker=? ORDER BY c.expires DESC LIMIT 1', (worker,)).fetchone()
    if row:
        require(not key or row['id'] == key, f"Finish {row['id']} first")
        require(not level or row['level'] == level, 'Resume outstanding work without --level first')
    elif key:
        row = db.execute(query + 'j.id=?', (key,)).fetchone()
        require(row, 'Unknown or unreviewed record')
        require(not row['token'] or row['expires'] <= now, 'Another worker holds this record')
    else:
        row = db.execute(query + '''c.outcome IS NULL AND (c.expires IS NULL OR c.expires<=?)
            AND (? IS NULL OR j.level=?) ORDER BY j.rowid LIMIT 1''', (now, level, level)).fetchone()
    if not row:
        return {'available': False}
    token = row['token'] if row['token'] and row['worker'] == worker else uuid.uuid4().hex
    db.execute('''INSERT INTO checks(id,worker,token,expires) VALUES (?,?,?,?) ON CONFLICT(id)
                  DO UPDATE SET worker=excluded.worker, token=excluded.token, expires=excluded.expires''',
               (row['id'], worker, token, now + LEASE))
    return dict(id=row['id'], batch=row['batch'], worker=worker, token=token, draft=json.loads(row['draft']),
                review=json.loads(row['review']), previous=json.loads(row['result'] or 'null'))


def source_problem(field, sources, phrase):
    """Return why the cited sources are insufficient, or None."""
    kinds = {source.split(':')[0].split('-')[0] for source in sources}
    if 'user' in kinds:
        return None
    if field == 'equivalent':
        pairs = {source for source in sources if source.startswith('tatoeba:')}
        if len(kinds & {'wiktionary', 'freedict', 'tatoeba'}) < 2 and not (phrase and len(pairs) >= 3):
            return 'needs two independent sources, or three Tatoeba pairs for a phrase'
        return None
    allowed = dict(meaning={'wiktionary'}, example={'wiktionary', 'tatoeba', 'ai'},
                   ipa={'wiktionary', 'wikipron'}, pos={'wiktionary', 'rule'})[field]
    return None if kinds & allowed else f'needs one of {sorted(allowed)}'


def validate_check(draft, senses):
    require(isinstance(senses, list) and len(senses) == 1 + len(draft['alternatives']), 'Check every sense in order')
    outcome = 'agreed'
    for index, sense in enumerate(senses):
        require(isinstance(sense, dict), 'Give an object for each sense')
        if set(sense) == {'drop'}:
            require(index and filled(sense['drop']), 'Drop only alternatives, with a reason')
            continue
        fields = {'meaning', 'equivalent', 'example', 'pos'} | (set() if index else {'ipa'})
        require(set(sense) == fields | {'russian'} and filled(sense['russian']), 'Check every field and add Russian')
        for field in fields:
            decision = sense[field]
            require(isinstance(decision, dict), f'Explain {field}')
            if set(decision) == {'drop'}:
                require(field in ('ipa', 'example') and filled(decision['drop']), f'Cannot drop {field}')
            elif set(decision) == {'ask'}:
                require(filled(decision['ask']), f'Write the question for {field}')
                outcome = 'ask'
            elif set(decision) == {'use', 'ask'}:
                # Usable for now, but not confirmed by sources. The question stays open.
                require(filled(decision['use']) and filled(decision['ask']), f'Give value and question for {field}')
                if outcome == 'agreed':
                    outcome = UNCONFIRMED
            else:
                require(set(decision) == {'use', 'sources'} and filled(decision['use']), f'Give value and sources for {field}')
                sources = decision['sources']
                require(isinstance(sources, list) and sources and all(map(filled, sources)), f'Cite sources for {field}')
                problem = source_problem(field, sources, ' ' in draft['term'])
                require(not problem, f'{field} {problem}')
    return outcome


def save_check(db, result, now):
    row = db.execute('SELECT c.*, j.draft FROM checks c JOIN jobs j USING(id) WHERE id=?', (result['id'],)).fetchone()
    require(row and row['token'] and row['token'] == result['token'] and row['worker'] == result['worker'],
            'Invalid or superseded claim')
    outcome = validate_check(json.loads(row['draft']), result['senses'])
    history = json.loads(row['history'])
    if row['result']:
        history.append(dict(outcome=row['outcome'], saved=row['saved'], senses=json.loads(row['result'])))
    db.execute('UPDATE checks SET outcome=?, result=?, saved=?, history=?, token=NULL, expires=NULL WHERE id=?',
               (outcome, json.dumps(result['senses'], ensure_ascii=False), now,
                json.dumps(history, ensure_ascii=False), row['id']))
    return dict(id=row['id'], outcome=outcome)


def check_status(db, now):
    counts = {level: Counter() for level in LEVELS}
    for level, outcome, expires in db.execute('''SELECT j.level, c.outcome, c.expires FROM jobs j
            LEFT JOIN checks c USING(id) WHERE j.outcome IS NOT NULL'''):
        counts[level]['claimed' if expires and expires > now else outcome or 'pending'] += 1
    outstanding = [dict(row, expired=row['expires'] <= now) for row in db.execute(
        'SELECT worker,id,expires FROM checks WHERE token IS NOT NULL ORDER BY expires')]
    return dict(levels=counts, outstanding=outstanding)


def questions(db, after, level=None):
    output = []
    for row in db.execute('''SELECT j.rowid AS position, j.id, j.draft, c.outcome, c.result FROM jobs j JOIN checks c USING(id)
            WHERE c.outcome IN ('ask',?) AND j.rowid>? AND (? IS NULL OR j.level=?) ORDER BY j.rowid LIMIT 20''',
                          (UNCONFIRMED, after, level, level)):
        draft = json.loads(row['draft'])
        asks = [dict(sense=index, russian=sense['russian'], field=field, use=decision.get('use'),
                     question=decision['ask'])
                for index, sense in enumerate(json.loads(row['result'])) for field, decision in sense.items()
                if isinstance(decision, dict) and 'ask' in decision]
        output.append(dict(position=row['position'], id=row['id'], term=draft['term'], unit=draft['unit'],
                           outcome=row['outcome'], asks=asks))
    return output


def status(db, now):
    counts = {level: Counter() for level in LEVELS}
    batches = set()
    pending = set()
    for level, batch, outcome, expires in db.execute('SELECT level,batch,outcome,expires FROM jobs'):
        counts[level][outcome or ('claimed' if expires and expires > now else 'pending')] += 1
        batches.add(batch)
        if not outcome:
            pending.add(batch)
    outstanding = [dict(row, expired=row['expires'] <= now) for row in db.execute(
        'SELECT worker,id,batch,expires FROM jobs WHERE token IS NOT NULL ORDER BY expires')]
    totals = sum(counts.values(), Counter())
    return dict(records=sum(totals.values()), batches=len(batches), reviewedBatches=len(batches - pending),
                totals=totals, levels=counts, outstanding=outstanding)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    for name in ('init', 'status', 'save', 'check-save'):
        commands.add_parser(name)
    take = commands.add_parser('next')
    take.add_argument('--worker', required=True)
    take.add_argument('--level', choices=LEVELS)
    check = commands.add_parser('check-next', help='Claim a reviewed record for source checking')
    check.add_argument('--worker', required=True)
    check.add_argument('--level', choices=LEVELS)
    check.add_argument('--id', help='Reopen one record, for example en:LEVEL:ID')
    asked = commands.add_parser('questions', help='List open questions, including records that need confirmation')
    asked.add_argument('--after', type=int, default=0, help='Last displayed queue position')
    asked.add_argument('--level', choices=LEVELS)
    inspect = commands.add_parser('show')
    inspect.add_argument('id')
    issues = commands.add_parser('issues')
    issues.add_argument('--after', type=int, default=0, help='Last displayed queue position')
    args = parser.parse_args()
    require(args.command == 'init' or DB.is_file(), 'Run init first')
    revision = fingerprint()
    result = json.load(sys.stdin) if args.command in ('save', 'check-save') else None
    DB.parent.mkdir(mode=0o700, exist_ok=True)
    with sqlite3.connect(DB, timeout=30) as db:
        db.row_factory = sqlite3.Row
        db.execute('BEGIN IMMEDIATE')
        now = int(time.time())
        if args.command == 'init' and not db.execute("SELECT 1 FROM sqlite_master WHERE name='snapshot'").fetchone():
            initialize(db, revision, records())
            require(revision == fingerprint(), 'Sources changed during initialization')
        require(db.execute('SELECT revision FROM snapshot').fetchone()[0] == revision,
                'Draft inputs changed. Preserve this checkpoint and reconcile before continuing.')
        if args.command == 'init':
            prepare_checks(db)
        checks = db.execute("SELECT 1 FROM sqlite_master WHERE name='checks'").fetchone()
        require(checks or args.command not in ('check-next', 'check-save', 'questions'), 'Run init first')
        if args.command == 'check-next':
            require(filled(args.worker), 'Provide a unique worker name')
            output = claim_check(db, args.worker, args.level, now, args.id)
        elif args.command == 'check-save':
            output = save_check(db, result, now)
        elif args.command == 'questions':
            output = questions(db, args.after, args.level)
        elif args.command == 'next':
            require(filled(args.worker), 'Provide a unique worker name')
            output = claim(db, args.worker, args.level, now)
        elif args.command == 'save':
            output = save(db, result, now)
        elif args.command == 'show':
            row = db.execute('SELECT id,batch,worker,draft,review,outcome,saved FROM jobs WHERE id=?',
                             (args.id,)).fetchone()
            require(row, 'Unknown record')
            output = dict(row)
            for field in ('draft', 'review'):
                if output[field]:
                    output[field] = json.loads(output[field])
            check = checks and db.execute(
                'SELECT worker,outcome,result,saved,history FROM checks WHERE id=?', (args.id,)).fetchone()
            if check:
                output['sourceCheck'] = dict(check, result=json.loads(check['result'] or 'null'),
                                             history=json.loads(check['history']))
        elif args.command == 'issues':
            output = [dict(row) for row in db.execute('''SELECT rowid AS position,id,batch,outcome FROM jobs
                WHERE rowid>? AND outcome IN ('correction','unresolved') ORDER BY rowid LIMIT 20''', (args.after,))]
        else:
            output = status(db, now)
            if checks:
                output['sourceCheck'] = check_status(db, now)
    print(json.dumps(output, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    try:
        main()
    except (ValueError, KeyError, TypeError, OSError, sqlite3.Error) as error:
        sys.exit(f'Review queue: {error}')
