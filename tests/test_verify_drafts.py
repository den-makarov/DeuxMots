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
        self.draft = dict(values=dict(self.fields, ipa='kæt'), pos='noun', alternatives=[self.fields])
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
