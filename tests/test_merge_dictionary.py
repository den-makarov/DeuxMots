import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import dictionary as d
import merge_dictionary as merge


class ReviewTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.db = d.connect(self.root / 'curated.sqlite')
        self.addCleanup(self.db.close)
        d.bootstrap(self.db, 'samples', d.ROOT / 'data/samples')
        card = d.working(self.db, 'samples')[0]['english'][0]
        self.ref = card['id']
        self.lexicon = self.root / 'reference.db'
        with sqlite3.connect(self.lexicon) as lex:
            lex.executescript('''PRAGMA user_version=4;
                CREATE TABLE entries(id INTEGER PRIMARY KEY,edition,word,lang_code,pos,senses,sounds,translations,forms);''')
            senses = [{'glosses': ['first'], 'examples': [{'text': 'One.'}]}, {'glosses': ['second']}]
            lex.execute("INSERT INTO entries VALUES (1,'en',?,'en','noun',?,null,null,null)",
                        (card['prompt'], json.dumps(senses)))
        self.snapshot = {'schemaVersion': 4, 'codeRevision': merge.PIN,
                         'dumps': {lang: {'sha256': 'a'*64, 'source': 'fixture'} for lang in ('en', 'fr')}}
        self.report = merge.prepare(self.db, 'samples', self.lexicon, self.snapshot)
        self.run = self.report['run']

    def test_resume_preserves_missing_cards_and_requires_explicit_review(self):
        self.assertEqual(self.report, merge.prepare(self.db, 'samples', self.lexicon, self.snapshot))
        self.assertEqual(self.report['languages']['en']['withExamples'], 1)
        self.assertEqual(self.db.execute('SELECT count(*) FROM merge_entries').fetchone()[0], 1)
        self.assertEqual(self.db.execute('SELECT count(*) FROM merge_rows').fetchone()[0], 20)
        report = merge.retain(self.db, self.run, 'test', '2026-12-16', 'Preserve')
        self.assertEqual(report['languages']['fr']['outcomes']['audio']['missing'], 10)
        self.assertEqual(self.db.execute('SELECT count(*) FROM decisions').fetchone()[0], 0)
        self.assertEqual(list(merge.forms('L’EXEMPLE', 'fr'))[-1], ('exemple', 'elided_article'))

    def test_wrong_sense_rolls_back_whole_batch_and_replay_is_idempotent(self):
        raw = self.db.execute('SELECT data FROM merge_rows WHERE card=?', (self.ref,)).fetchone()[0]
        first, second = sorted(json.loads(raw)['candidates'], key=lambda m: m['sense']['glosses'])
        def decision(match, field):
            item = merge.draft(self.db, self.run, self.ref, match['id'], field)
            item.update(value='One.', original='One.', decision='accepted', reuse='accepted',
                        reviewer='test', date='2026-12-16', reason='fixture', alignmentReason='fixture',
                        license='fixture', attribution='fixture', detailKind='example')
            return item
        path = self.root / 'batch.json'
        valid = decision(first, 'details')
        path.write_text(json.dumps([valid, decision(second, 'example')]))
        with self.assertRaisesRegex(ValueError, 'selected sense'):
            d.accept(self.db, 'samples', path)
        self.assertEqual(self.db.execute('SELECT count(*) FROM decision_history').fetchone()[0], 0)
        path.write_text(json.dumps([valid]))
        for _ in range(2):
            d.accept(self.db, 'samples', path)
        self.assertEqual(self.db.execute('SELECT count(*) FROM decision_history').fetchone()[0], 1)
        path.write_text(json.dumps(dict(valid, candidate=second['id'])))
        with self.assertRaisesRegex(ValueError, 'candidate'):
            d.accept(self.db, 'samples', path)
