#!/usr/bin/env python3
"""Compare one reviewed draft with open dictionaries and human translations, offline.

fetch downloads whole public datasets once, so no vocabulary is ever sent anywhere.
show prints private evidence for judgment. Matches are signals, not decisions.
"""
import argparse
import bz2
from collections import defaultdict
import json
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
import unicodedata
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / 'data/local/lexicon/crosscheck.db'
REFERENCE = ROOT / 'data/local/lexicon/staging/reference.db'
QUEUE = ROOT / 'data/private/level-enrichment/verification/progress.sqlite'
TATOEBA = 'https://downloads.tatoeba.org/exports/per_language/'
FREEDICT = 'https://download.freedict.org/dictionaries/'
FILES = {
    'eng.bz2': TATOEBA + 'eng/eng_sentences.tsv.bz2',
    'fra.bz2': TATOEBA + 'fra/fra_sentences.tsv.bz2',
    'rus.bz2': TATOEBA + 'rus/rus_sentences.tsv.bz2',
    'fra-links.bz2': TATOEBA + 'eng/eng-fra_links.tsv.bz2',
    'rus-links.bz2': TATOEBA + 'eng/eng-rus_links.tsv.bz2',
    'eng-fra.tar.xz': FREEDICT + 'eng-fra/0.1.6/freedict-eng-fra-0.1.6.src.tar.xz',
    'fra-eng.tar.xz': FREEDICT + 'fra-eng/0.4.1/freedict-fra-eng-0.4.1.src.tar.xz',
}
PLACEHOLDERS = r"\b(something|someone|somebody|sth|sb|quelque chose|quelqu'un|qqch|qqn)\b"
ARTICLES = r"^(to |the |an? |le |la |les |l'|une? |des |du |de la |se |s')"


def plain(text):
    text = unicodedata.normalize('NFC', text.lower().replace('’', "'").replace('\u0301', ''))
    text = re.sub(r'\([^)]*\)', ' ', text)
    text = re.sub(PLACEHOLDERS, ' ', text)
    text = re.sub(r"[^\w' -]", ' ', text)
    return re.sub(ARTICLES, '', ' '.join(text.split())).strip()


def options(text):
    return [part for part in map(plain, re.split(r'[;,/]', text or '')) if part]


def sentences(path):
    with bz2.open(path, 'rt', encoding='utf-8') as stream:
        for line in stream:
            number, _, text = line.rstrip('\n').split('\t', 2)
            yield int(number), text


def links(path):
    with bz2.open(path, 'rt', encoding='utf-8') as stream:
        for line in stream:
            left, right = line.split('\t')
            yield int(left), int(right)


def pairs(path):
    name = path.name.removesuffix('.tar.xz')
    with tarfile.open(path) as archive, archive.extractfile(f'{name}/{name}.tei') as stream:
        for _, node in ET.iterparse(stream):
            if node.tag.endswith('}entry'):
                heads = [item.text for item in node.iter() if item.tag.endswith('}orth')]
                quotes = [item.text for item in node.iter() if item.tag.endswith('}quote')]
                for head in filter(None, heads):
                    for quote in filter(None, quotes):
                        yield name, head, quote, plain(head), plain(quote)
                node.clear()


def build(folder, target):
    with sqlite3.connect(target) as db:
        db.executescript('''
            CREATE TABLE freedict (source TEXT, head TEXT, quote TEXT, head_key TEXT, quote_key TEXT);
            CREATE TABLE translation (eng INTEGER, lang TEXT, id INTEGER, text TEXT);
            CREATE VIRTUAL TABLE english USING fts5(text, tokenize='porter unicode61');
        ''')
        db.executemany('INSERT INTO freedict VALUES (?,?,?,?,?)', pairs(folder / 'eng-fra.tar.xz'))
        db.executemany('INSERT INTO freedict VALUES (?,?,?,?,?)', pairs(folder / 'fra-eng.tar.xz'))
        linked = set()
        for lang in ('fra', 'rus'):
            texts = dict(sentences(folder / f'{lang}.bz2'))
            rows = [(left, lang, right, texts[right])
                    for left, right in links(folder / f'{lang}-links.bz2') if right in texts]
            linked.update(row[0] for row in rows)
            db.executemany('INSERT INTO translation VALUES (?,?,?,?)', rows)
        db.executemany('INSERT INTO english(rowid,text) VALUES (?,?)',
                       (row for row in sentences(folder / 'eng.bz2') if row[0] in linked))
        db.executescript('''
            CREATE INDEX freedict_head ON freedict(head_key);
            CREATE INDEX freedict_quote ON freedict(quote_key);
            CREATE INDEX translation_english ON translation(eng);
        ''')


def fetch():
    if DB.is_file():
        return
    DB.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=DB.parent) as name:
        folder = Path(name)
        jobs = [subprocess.Popen(['curl', '-sSfL', '--retry', '2', '--max-time', '300', '-o',
                                  str(folder / file), url]) for file, url in FILES.items()]
        if any([job.wait() for job in jobs]):
            raise OSError('Download failed. Run fetch again later.')
        build(folder, folder / 'ready.db')
        (folder / 'ready.db').rename(DB)


def freedict(db, term, french):
    """Pairs for the English term in either direction, and whether they contain the French."""
    rows = db.execute('''SELECT DISTINCT source, head, quote, quote_key AS fr FROM freedict
                         WHERE source='eng-fra' AND head_key=:term
                         UNION SELECT DISTINCT source, head, quote, head_key FROM freedict
                         WHERE source='fra-eng' AND quote_key=:term''', dict(term=term)).fetchall()
    wanted = set(options(french))
    return [dict(source='freedict:' + row['source'], english=row['head'] if row['source'] == 'eng-fra' else row['quote'],
                 french=row['quote'] if row['source'] == 'eng-fra' else row['head'],
                 matches=row['fr'] in wanted) for row in rows]


def stems(text):
    # Crude French inflection tolerance. The reviewer still reads every pair.
    words = [word for word in re.split(r"[ '-]", text) if len(word) > 2]
    return [word if len(word) < 5 else word[:max(4, len(word) - 3)] for word in words]


def tatoeba(db, term, french, limit=6):
    wanted = [stems(option) for option in options(french)]
    words = re.findall(r"[\w']+", term)
    if not words:
        return []
    found = []
    phrase = '"' + ' '.join(words) + '"'
    rows = db.execute('''SELECT e.rowid AS eng, e.text, t.id, t.text AS fr FROM english e
                         JOIN translation t ON t.eng=e.rowid AND t.lang='fra'
                         WHERE english MATCH ? ORDER BY length(e.text) LIMIT 3000''', (phrase,))
    for row in rows:
        target = re.split(r"[ '’.,!?-]", row['fr'].lower())
        match = any(option and all(any(word.startswith(stem) for word in target) for stem in option)
                    for option in wanted)
        found.append((not match, len(row['text']), row, match))
    found.sort(key=lambda item: item[:2])
    output, seen = [], set()
    for _, _, row, match in found:
        if row['eng'] in seen:
            continue
        seen.add(row['eng'])
        russian = db.execute("SELECT text FROM translation WHERE eng=? AND lang='rus' LIMIT 1", (row['eng'],)).fetchone()
        output.append(dict(source=f"tatoeba:{row['eng']}-{row['id']}", english=row['text'], french=row['fr'],
                           russian=russian and russian[0], matches=match))
        if len(output) == limit:
            break
    return output


def wiktionary(db, term, french):
    """Translations listed by both editions. Senses still need to be matched by the reviewer."""
    wanted, found = set(options(french)), []

    def entries(word, language, edition):
        return db.execute('''SELECT id,pos,senses,translations FROM entries
                             WHERE word=? AND lang_code=? AND edition=?''', (word, language, edition)).fetchall()

    for row in entries(term, 'en', 'en'):
        groups = defaultdict(lambda: dict(fr=[], ru=[]))
        for item in json.loads(row['translations'] or '[]'):
            if item.get('lang_code') in ('fr', 'ru') and item.get('word'):
                groups[item.get('sense', '')][item['lang_code']].append(item['word'])
        for sense, values in groups.items():
            found.append(dict(source=f"wiktionary-en:{row['id']}", pos=row['pos'], sense=sense, french=values['fr'],
                              russian=values['ru'], matches=any(plain(word) in wanted for word in values['fr'])))
    for row in entries(term, 'en', 'fr'):
        for index, sense in enumerate(json.loads(row['senses'])):
            gloss = '; '.join(sense.get('glosses', []))
            found.append(dict(source=f"wiktionary-fr:{row['id']}#{index}", pos=row['pos'], french=[gloss],
                              matches=bool(wanted & set(options(gloss.rstrip('.'))))))
    for word in wanted:
        for row in entries(word, 'fr', 'fr'):
            for item in json.loads(row['translations'] or '[]'):
                if item.get('lang_code') == 'en' and plain(item.get('word') or '') == term:
                    found.append(dict(source=f"wiktionary-fr:{row['id']}", pos=row['pos'], sense=item.get('sense', ''),
                                      french=[word], matches=True))
        for row in entries(word, 'fr', 'en'):
            for index, sense in enumerate(json.loads(row['senses'])):
                gloss = '; '.join(sense.get('glosses', []))
                if term in options(gloss):
                    found.append(dict(source=f"wiktionary-en:{row['id']}#{index}", pos=row['pos'], sense=gloss,
                                      french=[word], matches=True))
    return sorted(found, key=lambda item: not item['matches'])


def proposed(draft, review):
    """Values after the first review, primary sense first. None means still open."""
    for source, decisions in zip([dict(draft['values'], pos=draft['pos'])] + draft['alternatives'], review):
        yield {field: source[field] if decision == 'ok' else decision.get('propose')
               for field, decision in decisions.items() if field != 'evidence'}


def families(sources):
    return {source.split(':')[0].split('-')[0] for source in sources}


def evidence(cross, reference, term, french):
    key = plain(term)
    found = dict(wiktionary=wiktionary(reference, key, french), freedict=freedict(cross, key, french),
                 tatoeba=tatoeba(cross, key, french))
    agree = sorted(families(item['source'] for rows in found.values() for item in rows if item['matches']))
    return dict(agreeingFamilies=agree, **found)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('fetch', help='Download the public datasets once')
    show = commands.add_parser('show', help='Print evidence for every sense of a reviewed record')
    show.add_argument('id')
    show.add_argument('--french', help='Try another French equivalent for the main sense')
    args = parser.parse_args()
    if args.command == 'fetch':
        fetch()
        print(f'Ready: {DB.relative_to(ROOT)}')
        return
    if not DB.is_file():
        raise ValueError('Run fetch first')
    connections = [sqlite3.connect(path.as_uri() + '?mode=ro', uri=True) for path in (DB, REFERENCE, QUEUE)]
    for connection in connections:
        connection.row_factory = sqlite3.Row
    cross, reference, queue = connections
    row = queue.execute('SELECT draft, review FROM jobs WHERE id=?', (args.id,)).fetchone()
    if not row or not row['review']:
        raise ValueError('Unknown or unreviewed record')
    draft = json.loads(row['draft'])
    output = []
    for index, values in enumerate(proposed(draft, json.loads(row['review']))):
        french = args.french if args.french and not index else values['equivalent']
        limits = evidence(cross, reference, draft['term'], french or '')
        limits['wiktionary'] = limits['wiktionary'][:8]
        limits['freedict'] = limits['freedict'][:8]
        output.append(dict(proposed=values, **limits))
    print(json.dumps(dict(id=args.id, unit=draft['unit'], term=draft['term'], senses=output),
                     ensure_ascii=False, indent=1))


if __name__ == '__main__':
    try:
        main()
    except (ValueError, OSError, sqlite3.Error) as error:
        sys.exit(f'Cross-check: {error}')
