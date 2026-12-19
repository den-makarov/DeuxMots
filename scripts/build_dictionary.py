#!/usr/bin/env python3
"""Validate editable CSV dictionaries and generate the browser data module."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
EN_FIELDS = {'id', 'unit', 'term', 'meaning', 'french analogue', 'use example eng'}
FR_FIELDS = {'id', 'chapter', 'word', 'translation', 'sentence example', 'explanation eng', 'explanation fr'}


def read_rows(path, required):
    with path.open(encoding='utf-8-sig', newline='') as source:
        reader = csv.DictReader(source)
        headers = reader.fieldnames or []
        if len(set(headers)) != len(headers):
            raise ValueError(f'{path.name}: duplicate CSV column names')
        if not required.issubset(headers):
            raise ValueError(f'{path.name}: missing required columns')
        rows, ids = [], set()
        for line, row in enumerate(reader, 2):
            if None in row or any(value is None for value in row.values()):
                raise ValueError(f'{path.name}:{line}: malformed CSV row')
            row = {key: value.strip() for key, value in row.items()}
            if not row['id'].isascii() or not row['id'].isdigit() or int(row['id']) < 1:
                raise ValueError(f'{path.name}:{line}: invalid ID')
            row['id'] = str(int(row['id']))
            if row['id'] in ids:
                raise ValueError(f'{path.name}:{line}: duplicate ID {row["id"]}')
            ids.add(row['id'])
            rows.append(row)
        return rows



def optional_metadata(row, card):
    if row.get('ipa'):
        card['ipa'] = row['ipa']
    if row.get('dictionaryUrl'):
        url = urlparse(row['dictionaryUrl'])
        if (url.scheme != 'https' or url.netloc != 'www.larousse.fr'
                or not url.path.startswith('/dictionnaires/francais/')):
            raise ValueError(f'French entry {row["id"]}: invalid Larousse dictionary URL')
        card['dictionaryUrl'] = row['dictionaryUrl']
    return card


LEVELS = ['elementary', 'pre-intermediate', 'upper-intermediate', 'advanced']
TYPES = ['words', 'collocations', 'idioms', 'phrasal-verbs']
DEFAULT = ('pre-intermediate', 'words')


def english_unit(row):
    if 'levelId' not in row and 'typeId' not in row:
        return (*DEFAULT, row['unit'])
    if row.get('levelId') not in LEVELS or row.get('typeId') not in TYPES:
        raise ValueError(f"English entry {row['id']}: supply valid levelId and typeId together")
    return row['levelId'], row['typeId'], row['unit']


def with_curriculum(payload):
    # Older curated baselines lack placement. Adapt in memory without editing their source.
    for group in payload['groups']:
        if 'levelId' not in group and 'typeId' not in group:
            group['levelId'], group['typeId'] = DEFAULT
    def options(keys):
        return [{'id': key, 'title': key.replace('-', ' ').capitalize() if key in TYPES
                 else key.capitalize()} for key in keys]
    payload['curriculum'] = {'levels': options(LEVELS), 'types': options(TYPES),
                             'levelId': DEFAULT[0], 'typeId': DEFAULT[1]}
    return payload


def build(english, french):
    groups, group_map, en_cards, fr_cards = [], {}, [], []
    french_groups, french_group_map = [], {}
    report = {'english': {'total': len(english), 'incomplete': 0, 'duplicates': 0},
              'french': {'total': len(french), 'incomplete': 0, 'duplicates': 0}}
    seen = set()
    for row in english:
        if not row['unit'] or not row['term']:
            raise ValueError(f'English entry {row["id"]}: missing unit or term')
        unit = english_unit(row)
        level, kind, title = unit
        if unit not in group_map:
            # Keep the original ID for every existing unit.
            identity = title if unit[:2] == DEFAULT else '\0'.join(unit)
            group = {'id': 'en-' + hashlib.sha256(identity.encode()).hexdigest()[:16],
                     'levelId': level, 'typeId': kind,
                     'title': title, 'total': 0, 'available': 0, 'incomplete': 0, 'duplicates': 0}
            group_map[unit] = group
            groups.append(group)
        group = group_map[unit]
        group['total'] += 1
        if not all(row[key] for key in ('meaning', 'french analogue', 'use example eng')):
            group['incomplete'] += 1
            report['english']['incomplete'] += 1
            continue
        key = (unit, row['term'].casefold(), row['meaning'].casefold())
        if key in seen:
            group['duplicates'] += 1
            report['english']['duplicates'] += 1
            continue
        seen.add(key)
        group['available'] += 1
        en_cards.append({'id': 'en:' + row['id'], 'groupId': group['id'], 'prompt': row['term'],
                         'meaning': row['meaning'], 'equivalent': row['french analogue'],
                         'example': row['use example eng'], **({'ipa': row['ipa']} if row.get('ipa') else {})})
    seen = set()
    for row in french:
        if not row['word']:
            raise ValueError(f'French entry {row["id"]}: missing word')
        # Older CSVs without topics remain usable as one beginner group.
        title = row.get('group', 'Beginner French')
        if not title:
            raise ValueError(f'French entry {row["id"]}: missing group')
        if title not in french_group_map:
            group = {'id': 'fr-' + hashlib.sha256(title.encode()).hexdigest()[:16],
                     'title': title, 'total': 0, 'available': 0, 'incomplete': 0, 'duplicates': 0}
            french_group_map[title] = group
            french_groups.append(group)
        group = french_group_map[title]
        group['total'] += 1
        if not row['translation']:
            group['incomplete'] += 1
            report['french']['incomplete'] += 1
            continue
        key = (row['word'].casefold().replace('’', "'"), row['translation'].casefold())
        if key in seen:
            group['duplicates'] += 1
            report['french']['duplicates'] += 1
            continue
        seen.add(key)
        group['available'] += 1
        # Explanations that simply repeat the translation or a placeholder add no value.
        meaning = row['explanation eng']
        if meaning.casefold() == row['translation'].casefold() or meaning.startswith('In this sentence,'):
            meaning = ''
        explanation = row['explanation fr']
        if explanation.startswith('Dans cette phrase,'):
            explanation = ''
        fr_cards.append(optional_metadata(row, {'id': 'fr:' + row['id'], 'groupId': group['id'],
                         'chapter': row['chapter'], 'prompt': row['word'],
                         'equivalent': row['translation'], 'meaning': meaning,
                         'explanationFr': explanation, 'example': row['sentence example']}))
    report['english']['available'] = len(en_cards)
    report['french']['available'] = len(fr_cards)
    return with_curriculum({'groups': groups, 'frenchGroups': french_groups, 'english': en_cards, 'french': fr_cards, 'coverage': report})


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data-dir', type=Path, default=ROOT / 'data' / 'samples',
                        help='CSV directory (default: bundled public samples)')
    parser.add_argument('--english-csv', type=Path, help='override the English CSV input')
    parser.add_argument('--french-csv', type=Path, help='override the French CSV input')
    parser.add_argument('--output', type=Path, default=ROOT / 'src' / 'dictionaries.generated.js',
                        help='generated JavaScript module path')
    args = parser.parse_args(argv)
    english_path = args.english_csv or args.data_dir / 'english-terms.csv'
    french_path = args.french_csv or args.data_dir / 'french-candidates.csv'
    output = args.output
    temporary = output.with_suffix('.tmp')
    try:
        inputs = {english_path.resolve(), french_path.resolve()}
        if output.resolve() in inputs or temporary.resolve() in inputs:
            raise ValueError('Output must not replace an input CSV')
        dictionary = build(read_rows(english_path, EN_FIELDS), read_rows(french_path, FR_FIELDS))
        output.parent.mkdir(parents=True, exist_ok=True)
        temporary.write_text('// Generated by make build; edit the selected source CSVs instead.\nexport const dictionaries = '
                             + json.dumps(dictionary, ensure_ascii=False, indent=2) + ';\n', encoding='utf-8')
        temporary.replace(output)
    except (OSError, ValueError) as error:
        parser.exit(1, f'Dictionary build failed: {error}\n')
    print(json.dumps(dictionary['coverage'], indent=2))


if __name__ == '__main__':
    main()
