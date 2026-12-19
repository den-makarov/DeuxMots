#!/usr/bin/env python3
"""Look up real local reference entries without changing curated learning cards."""
import argparse
import json
from pathlib import Path
import sqlite3


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('word')
    parser.add_argument('--language', choices=('en', 'fr'), default='en')
    parser.add_argument('--edition', choices=('en', 'fr'), default='en')
    parser.add_argument('--db', type=Path, default=Path('data/local/lexicon/staging/reference.db'))
    args = parser.parse_args()
    with sqlite3.connect(args.db.resolve().as_uri() + '?mode=ro', uri=True) as db:
        db.row_factory = sqlite3.Row
        rows = db.execute('SELECT word,edition,lang_code,pos,senses,sounds,translations,forms FROM entries WHERE word=? AND edition=? AND lang_code=? ORDER BY pos', (args.word, args.edition, args.language)).fetchall()
    entries = []
    for row in rows:
        entry = dict(row)
        for key in ('senses', 'sounds', 'translations', 'forms'):
            entry[key] = json.loads(entry[key] or '[]')
        entries.append(entry)
    print(json.dumps({'word': args.word, 'entries': entries, 'review': 'unreviewed reference data'}, ensure_ascii=False, indent=2))
    if not entries:
        parser.exit(1, 'No matching reference entry\n')


if __name__ == '__main__':
    main()
