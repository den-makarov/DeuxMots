import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from review_preview import attach_review, LEVELS, FIELDS


class ReviewPreviewTests(unittest.TestCase):
    def test_same_id_and_title_across_levels_and_invalid_assignments(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / 'level-enrichment'
            folder.mkdir()
            items, jobs = [], []
            for level in LEVELS:
                (root / (level + '.csv')).write_text(
                    'id,unit,term,meaning,french analogue,use example eng,ipa\n1,Test,fixture,,,,\n')
                items.append(dict(level=level, id='1', term='fixture', unit='Test', status='draft',
                                  accepted=False, values=dict.fromkeys(FIELDS, ''), local=list(FIELDS),
                                  network=[], proposals={'meaning': 'Suggestion'}, pages=[]))
                jobs.append(dict(level=level, unit='Test', task=f'local-{level}-001',
                                 rows=[dict(id='1', term='fixture', needs=list(FIELDS), verify=[])]))
            (folder / 'ledger.jsonl').write_text('\n'.join(map(json.dumps, items)))

            def preview(batches):
                (folder / 'local-review.jsonl').write_text('\n'.join(map(json.dumps, batches)))
                data = dict(groups=[], english=[], coverage={})
                attach_review(data, root)
                return data

            data = preview(jobs)
            self.assertEqual(len({c['id'] for c in data['english']}), 3)
            self.assertEqual(len({c['groupId'] for c in data['english']}), 3)
            for card, group, job in zip(data['english'], data['groups'], jobs):
                self.assertEqual(group['levelId'], job['level'])
                self.assertEqual(card['groupId'], group['id'])
                self.assertEqual(card['batch'], job['task'])
                self.assertEqual(card['proposed'], ['meaning'])
            for invalid in (jobs[:-1], jobs + jobs[:1], [dict(jobs[0], unit='Wrong'), *jobs[1:]]):
                with self.assertRaises(ValueError):
                    preview(invalid)

            overlay = folder / 'context.jsonl'
            drafts = [dict(level=item['level'], id='1', term='fixture', unit='Test', original=item['values'],
                           status='draft', accepted=False, pos='noun', evidence={},
                           values=dict(meaning='First sense', equivalent='', ipa='', example=''),
                           alternatives=[dict(meaning='Second sense', equivalent='autre', pos='noun',
                                              example='', evidence={'private': True})]) for item in items]
            overlay.write_text('\n'.join(map(json.dumps, drafts)))
            card = preview(jobs)['english'][0]
            self.assertEqual(card['meaning'], 'First sense')
            self.assertEqual(card['alternatives'][0]['meaning'], 'Second sense')
            self.assertNotIn('evidence', card['alternatives'][0])

            use = lambda value: dict(use=value, sources=['tatoeba:1-2'])  # noqa: E731
            sense = dict(russian='x', meaning=use('First sense'), equivalent=dict(use='mot', ask='Is it right?'),
                         example=use('An example.'), pos=use('noun'), ipa={'drop': 'None'})
            checks = {f'en:{level}:1': ('needs confirmation', [sense, {'drop': 'Duplicate'}]) for level in LEVELS}
            data = dict(groups=[], english=[], coverage={})
            pages = attach_review(data, root, checks)
            card = data['english'][0]
            self.assertEqual((card['equivalent'], card['ipa'], card['alternatives']), ('mot', '', []))
            self.assertEqual(card['proposed'], ['equivalent', 'example'])
            self.assertEqual(card['verification'], 'needs confirmation')
            self.assertEqual(card['unconfirmed'], ['equivalent'])
            self.assertEqual(data['groups'][0]['verification'], {'needs confirmation': 1})
            self.assertIn('https://tatoeba.org/sentences/show/1', pages)
            with self.assertRaises(ValueError):
                attach_review(dict(groups=[], english=[], coverage={}), root, {})
            overlay.write_text(json.dumps(drafts[0]))
            with self.assertRaises(ValueError):
                preview(jobs)
