import json
from pathlib import Path
import sqlite3
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import verify_drafts as queue


class QueueTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.db.row_factory = sqlite3.Row
        self.fields = dict(meaning='A pet', equivalent='chat', example='A cat sleeps.', pos='noun')
        self.draft = dict(values=dict(self.fields, ipa='kæt'), pos='noun', alternatives=[self.fields],
                          term='cat', unit='Pets')
        self.draft['values'].pop('pos')
        self.review = dict.fromkeys(self.fields, 'ok')
        self.review['evidence'] = 'Fixture sense 1'
        queue.initialize(self.db, 'revision', [
            (level + ':1', level, level + '-001', json.dumps(self.draft)) for level in queue.LEVELS
        ])

    def test_resume_reclaim_and_reject_stale_writes(self):
        first = queue.claim(self.db, 'one', 'elementary', 10)
        self.assertEqual(first, queue.claim(self.db, 'one', None, 11))
        self.assertFalse(queue.claim(self.db, 'two', 'elementary', 12)['available'])
        other = queue.claim(self.db, 'two', None, 13)
        self.assertNotEqual(first['id'], other['id'])
        replacement = queue.claim(self.db, 'three', 'elementary', 11 + queue.LEASE)
        for job in (first, replacement):
            job['senses'] = [dict(self.review, ipa='ok'), self.review]
        with self.assertRaises(ValueError):
            queue.save(self.db, first, 2000)
        self.assertEqual(queue.save(self.db, replacement, 2000)['outcome'], 'verified')
        with self.assertRaises(ValueError):
            queue.save(self.db, replacement, 2001)
        self.assertEqual(queue.status(self.db, 2001)['reviewedBatches'], 1)
        self.assertFalse(queue.claim(self.db, 'three', 'elementary', 2001)['available'])

    def test_no_missing_fields_senses_evidence_or_false_blank_approvals(self):
        primary = dict(self.review, ipa='ok')
        for senses in ([primary], [self.review, self.review], [primary, dict(self.review, evidence='')],
                       [primary, dict(self.review, example={'reason': 'unclear'})]):
            with self.assertRaises(ValueError):
                queue.validate(self.draft, senses)
        self.draft['values']['ipa'] = ''
        with self.assertRaises(ValueError):
            queue.validate(self.draft, [primary, self.review])
        primary['ipa'] = dict(propose='kæt', reason='UK pronunciation in fixture')
        self.assertEqual(queue.validate(self.draft, [primary, self.review]), 'correction')
        self.review['example'] = dict(reason='No attestation', next='Find an example')
        self.assertEqual(queue.validate(self.draft, [primary, self.review]), 'unresolved')

    def test_outstanding_claims_and_expiry(self):
        queue.claim(self.db, 'one', None, 10)
        before = queue.status(self.db, 10)
        self.assertEqual(before['totals']['claimed'], 1)
        self.assertEqual(before['outstanding'][0]['worker'], 'one')
        after = queue.status(self.db, 10 + queue.LEASE)
        self.assertTrue(after['outstanding'][0]['expired'])
        self.assertEqual(after['totals']['pending'], 3)

    def checked(self, **changes):
        sources = ['wiktionary-en:1', 'tatoeba:1-2']
        fields = {field: dict(use='x', sources=list(sources)) for field in ('meaning', 'equivalent', 'example', 'pos')}
        return dict(fields, ipa={'drop': 'Phrase'}, russian='кошка', **changes)

    def test_source_check_keeps_review_resumes_and_reopens(self):
        queue.prepare_checks(self.db)
        self.assertFalse(queue.claim_check(self.db, 'one', 'elementary', 10)['available'])
        job = queue.claim(self.db, 'one', 'elementary', 10)
        queue.save(self.db, dict(job, senses=[dict(self.review, ipa='ok'), self.review]), 11)
        first = queue.claim_check(self.db, 'one', 'elementary', 12)
        self.assertEqual(first, queue.claim_check(self.db, 'one', 'elementary', 13))
        self.assertFalse(queue.claim_check(self.db, 'two', 'elementary', 14)['available'])
        with self.assertRaises(ValueError):
            queue.claim_check(self.db, 'two', None, 14, first['id'])
        taken = queue.claim_check(self.db, 'two', 'elementary', 13 + queue.LEASE)
        senses = [self.checked(), {'drop': 'Duplicate'}]
        senses[0]['equivalent'] = {'ask': 'chat or chatte?'}
        with self.assertRaises(ValueError):
            queue.save_check(self.db, dict(first, senses=senses), 2000)
        self.assertEqual(queue.save_check(self.db, dict(taken, senses=senses), 2000)['outcome'], 'ask')
        self.assertEqual(queue.questions(self.db, 0)[0]['asks'][0]['question'], 'chat or chatte?')
        self.assertFalse(queue.claim_check(self.db, 'two', 'elementary', 2001)['available'])
        again = queue.claim_check(self.db, 'two', 'elementary', 2001, first['id'])
        self.assertEqual(again['previous'], senses)
        senses[0]['equivalent'] = dict(use='chat', ask='chat or chatte?')
        self.assertEqual(queue.save_check(self.db, dict(again, senses=senses), 2001)['outcome'], queue.UNCONFIRMED)
        listed = queue.questions(self.db, 0)[0]
        self.assertEqual((listed['outcome'], listed['asks'][0]['use']), (queue.UNCONFIRMED, 'chat'))
        self.assertEqual(queue.check_status(self.db, 2001)['levels']['elementary'][queue.UNCONFIRMED], 1)
        self.assertFalse(queue.claim_check(self.db, 'two', 'elementary', 2001)['available'])
        again = queue.claim_check(self.db, 'two', 'elementary', 2001, first['id'])
        senses[0]['equivalent'] = dict(use='chat', sources=['user:Cambridge'])
        self.assertEqual(queue.save_check(self.db, dict(again, senses=senses), 2002)['outcome'], 'agreed')
        self.assertEqual(queue.questions(self.db, 0), [])
        row = self.db.execute('SELECT history FROM checks').fetchone()
        self.assertEqual(len(json.loads(row[0])), 2)
        self.assertEqual(queue.status(self.db, 2003)['totals']['verified'], 1)
        self.assertEqual(queue.check_status(self.db, 2003)['levels']['elementary']['agreed'], 1)

    def test_source_check_requires_independent_sources_and_russian(self):
        draft = dict(self.draft, term='cat', alternatives=[])
        good = self.checked()
        self.assertEqual(queue.validate_check(draft, [good]), 'agreed')
        labelled = dict(use='x', ask='Is x right?')
        self.assertEqual(queue.validate_check(draft, [dict(good, equivalent=labelled)]), queue.UNCONFIRMED)
        for meaning in ({'ask': 'Which?'}, labelled):
            expected = queue.UNCONFIRMED if meaning is labelled else 'ask'
            self.assertEqual(queue.validate_check(draft, [dict(good, equivalent=labelled, meaning=meaning)]), expected)
        one_family = dict(use='x', sources=['wiktionary-en:1', 'wiktionary-fr:2'])
        three_pairs = dict(use='x', sources=['tatoeba:1-1', 'tatoeba:2-2', 'tatoeba:3-3'])
        for change in ({'russian': ''}, {'equivalent': one_family}, {'equivalent': three_pairs}, {'equivalent': dict(labelled, use='')},
                       {'meaning': {'drop': 'Hard'}}, {'meaning': dict(use='x', sources=['ai'])}):
            with self.assertRaises(ValueError):
                queue.validate_check(draft, [dict(good, **change)])
        with self.assertRaises(ValueError):
            queue.validate_check(draft, [{'drop': 'Main sense'}])
        draft['term'] = 'big cat'
        self.assertEqual(queue.validate_check(draft, [dict(good, equivalent=three_pairs)]), 'agreed')
