"""Assemble a separate, read-only private review preview. Never publish to learner releases."""
import argparse
import json
import re
import sqlite3
from urllib.parse import quote

from build_dictionary import EN_FIELDS, ROOT, build, read_rows, with_curriculum
from dictionary import digest, verify_release, write_release

LEVELS = ('elementary', 'upper-intermediate', 'advanced')
FIELDS = {'meaning': 'meaning', 'french analogue': 'equivalent', 'use example eng': 'example', 'ipa': 'ipa'}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def load_checks():
    """Read every finished source check from the private queue without changing it."""
    from verify_drafts import DB, UNCONFIRMED, fingerprint  # verify_drafts imports this module
    require(DB.is_file(), 'Missing verification queue')
    db = sqlite3.connect(DB.as_uri() + '?mode=ro', uri=True)
    try:
        require(db.execute('SELECT revision FROM snapshot').fetchone()[0] == fingerprint(),
                'Draft inputs changed after verification')
        rows = db.execute('SELECT j.id, c.outcome, c.result FROM jobs j LEFT JOIN checks c USING(id)').fetchall()
    finally:
        db.close()
    require(all(row[1] in ('agreed', UNCONFIRMED) for row in rows), 'Finish the source checks first')
    return {key: (outcome, json.loads(result)) for key, outcome, result in rows}


def apply_check(card, check, pages):
    """Replace draft values with checked ones and list the fields that differ from the draft."""
    outcome, senses = check
    kept = []
    for sense in senses:
        if set(sense) == {'drop'}:
            continue
        kept.append({field: sense.get(field, {}).get('use', '') for field in
                     ('meaning', 'equivalent', 'example', 'pos', 'ipa')})
        for source in sense['example'].get('sources', []):
            if source.startswith('tatoeba:'):
                pages.add('https://tatoeba.org/sentences/show/' + source[8:].split('-')[0])
    main = kept[0]
    require(main['meaning'] and main['equivalent'], 'A checked card needs a meaning and French')
    card['proposed'] = [name for name in FIELDS.values() if card[name].strip() != main[name].strip()]
    card.update({name: main[name] for name in FIELDS.values()}, partOfSpeech=main['pos'], network=[],
                verification=outcome,
                unconfirmed=[name for name in FIELDS.values() if 'ask' in senses[0].get(name, {})],
                alternatives=[{k: s[k] for k in ('meaning', 'equivalent', 'example', 'pos')} for s in kept[1:]])


def attach_review(data, directory, checks=None):
    folder = directory / 'level-enrichment'
    context = {}
    overlay = folder / 'context.jsonl'
    if overlay.exists():
        for line in overlay.read_text().splitlines():
            draft = json.loads(line)
            key = draft['level'], draft['id']
            require(key not in context and draft['status'] == 'draft' and draft['accepted'] is False,
                    'Expected unique context drafts')
            context[key] = draft
    ledger = {}
    for line in (folder / 'ledger.jsonl').read_text().splitlines():
        item = json.loads(line)
        key = item['level'], item['id']
        require(key not in ledger and item['status'] == 'draft' and item['accepted'] is False,
                'Expected unique drafts in the private ledger')
        ledger[key] = item

    require(not overlay.exists() or context.keys() == ledger.keys(), 'Incomplete context review')
    tasks = set()
    assignments = {}
    for line in (folder / 'local-review.jsonl').read_text().splitlines():
        job = json.loads(line)
        task, level = job['task'], job['level']
        require(level in LEVELS and re.fullmatch(f'local-{level}-[0-9]+', task) and task not in tasks
                and 0 < len(job['rows']) <= 20, 'Invalid local review batch')
        tasks.add(task)
        for row in job['rows']:
            key = level, row['id']
            item = ledger.get(key)
            require(item and key not in assignments and job['unit'] == item['unit']
                    and row['term'] == item['term'] and row['needs'] == item['local']
                    and set(row['verify']) == {k for k, v in item['values'].items() if v},
                    'Stale or duplicate batch assignment')
            assignments[key] = task

    groups, cards = [], []
    pages = set()
    for level in LEVELS:
        rows = read_rows(directory / (level + '.csv'), EN_FIELDS | {'ipa'})
        require(rows and not any(g.get('levelId') == level for g in data['groups']),
                'Missing review rows or level already published')
        # Use the normal curriculum identity and CSV order, including incomplete prompts.
        units = build([dict(r, levelId=level, typeId='words') for r in rows], [])['groups']
        by_title = {}
        for unit in units:
            group = dict(id='review-' + unit['id'], title=unit['title'], levelId=level,
                         typeId='words', available=unit['total'], total=unit['total'], batches=[])
            groups.append(group)
            by_title[group['title']] = group
        for row in rows:
            key = level, row['id']
            item = ledger.pop(key, None)
            task = assignments.pop(key, None)
            require(item and task and all(item[k] == row[k] for k in ('term', 'unit'))
                    and item['values'] == {k: row[k] for k in FIELDS}
                    and set(item['proposals']) <= set(item['local'])
                    and sorted(item['local'] + item['network']) == sorted(k for k in FIELDS if not row[k]),
                    'CSV, ledger and local batches must describe the same draft')
            group = by_title[row['unit']]
            if task not in group['batches']:
                group['batches'].append(task)
            card = {'id': f"en:{level}:{row['id']}", 'groupId': group['id'], 'prompt': row['term'],
                    'batch': task, 'proposed': [FIELDS[k] for k in item['proposals']],
                    'network': [FIELDS[k] for k in item['network']]}
            for field, name in FIELDS.items():
                card[name] = row[field] or item['proposals'].get(field, '')
                require(isinstance(card[name], str), 'Invalid review field')
            if context:
                draft = context[key]
                require(draft['term'] == row['term'] and draft['unit'] == row['unit']
                        and draft['original'] == item['values']
                        and set(draft['values']) == set(FIELDS.values())
                        and all(isinstance(v, str) for v in draft['values'].values())
                        and draft['values']['meaning'].strip(), 'Stale or invalid context draft')
                card.update(draft['values'])
                card['proposed'] = [name for k, name in FIELDS.items() if card[name] and card[name] != row[k]]
                card['network'] = []
                card['partOfSpeech'] = draft['pos']
                card['alternatives'] = []
                for sense in draft['alternatives']:
                    require(all(isinstance(sense[k], str) for k in ('meaning', 'equivalent', 'example', 'pos'))
                            and sense['meaning'].strip(), 'Invalid alternative meaning')
                    card['alternatives'].append({k: sense[k] for k in ('meaning', 'equivalent', 'example', 'pos')})
                for sense in [draft, *draft['alternatives']]:
                    for field in ('source', 'usageSource'):
                        source = sense['evidence'].get(field, '')
                        if re.fullmatch(r'https://(en|fr)\.wiktionary\.org/wiki/\S+', source):
                            pages.add(source)
            if checks is not None:
                require(card['id'] in checks, 'Missing source check')
                apply_check(card, checks[card['id']], pages)
                counts = group.setdefault('verification', {})
                counts[card['verification']] = counts.get(card['verification'], 0) + 1
            cards.append(card)
            pages.update(url for url in item['pages'] if re.fullmatch(r'https://(en|fr)\.wiktionary\.org/wiki/\S+', url))
            pages.add('https://en.wiktionary.org/wiki/' + quote(row['term'], safe=''))
    require(not ledger and not assignments, 'Unmatched review rows')
    data['groups'].extend(groups)
    data['english'].extend(cards)
    with_curriculum(data)
    data['coverage']['review'] = dict(rows=len(cards), groups=len(groups), batches=len(tasks))
    return sorted(pages)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--lan', action='store_true', help='Build a private LAN release including labeled drafts')
    parser.add_argument('--verified', action='store_true', help='Show source-checked values from the private queue')
    parser.add_argument('--accept-cards', nargs='*', default=[], metavar='ID',
                        help='Card IDs reviewed for removal or a changed prompt')
    args = parser.parse_args()
    base = ROOT / 'data/local/private-migration/releases'
    revision = (base / 'current').read_text().strip()
    require(re.fullmatch('[a-f0-9]{64}', revision), 'Invalid base release')
    source = base / revision
    release = verify_release(source)
    require(release['collection'] == 'private', 'Expected private base release')
    data = release['data']
    pages = attach_review(data, ROOT / 'data/private', load_checks() if args.verified else None)
    static = source / 'static'
    media = {p.name: p.read_bytes() for p in (static / 'media').iterdir() if p.is_file()}
    notices = (static / 'THIRD_PARTY_NOTICES.md').read_text()
    notices += ('\n\nPrivate review drafts include selected and adapted definitions, examples, translations '
                'and IPA from Wiktionary contributors via Kaikki and WikiPron under CC BY-SA 4.0. '
                'Entry and history links for reference only.\n' + '\n'.join(pages))
    if args.verified:
        notices += ('\n\nExample sentences linked to tatoeba.org are by Tatoeba contributors under CC BY 2.0 FR. '
                    'Sentence pages name their authors.')
    output = 'private-enriched' if args.lan else 'review-preview'
    if args.lan:
        require((ROOT / 'data/private/level-enrichment/context.jsonl').is_file(), 'Missing enriched drafts')
    result = write_release(ROOT / 'data/local' / output / 'releases', 'private' if args.lan else 'private-review', revision,
                           data, [], media, notices, data['coverage']['review'], args.accept_cards)
    print(json.dumps(result))


if __name__ == '__main__':
    main()
