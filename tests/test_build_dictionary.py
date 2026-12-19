import csv
from contextlib import redirect_stderr, redirect_stdout
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest

spec = importlib.util.spec_from_file_location('build_dictionary', Path(__file__).resolve().parents[1] / 'scripts' / 'build_dictionary.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def english(id='1', unit='First', **changes):
    return {'id': id, 'unit': unit, 'term': 'hello', 'meaning': 'A greeting.', 'french analogue': 'bonjour', 'use example eng': 'Hello, Sam!', **changes}


def french(id='1', word='Bonjour', **changes):
    return {'id': id, 'chapter': '01', 'word': word, 'translation': 'hello', 'sentence example': 'Bonjour, Sam !',
            'explanation eng': 'hello', 'explanation fr': 'Dans cette phrase, bonjour s’emploie dans le contexte donné.', **changes}


class DictionaryTests(unittest.TestCase):
    def test_units_with_repeated_titles_are_scoped_by_course(self):
        rows = [english(), english('2', levelId='advanced', typeId='idioms'),
                english('3', levelId='advanced', typeId='words'),
                english('4', levelId='pre-intermediate', typeId='words')]
        result = module.build(rows, [])
        self.assertEqual(len({c['groupId'] for c in result['english']}), 3)
        self.assertEqual(result['groups'][0]['id'], module.build([english()], [])['groups'][0]['id'])
        self.assertEqual(result['groups'][0]['duplicates'], 1)
        for invalid in [english(levelId='advanced'), english(levelId='unknown', typeId='words')]:
            with self.assertRaises(ValueError):
                module.build([invalid], [])

    def test_groups_coverage_and_deduplication(self):
        data = module.build([english(), english('2', **{'meaning': ''}), english('3', 'Other')], [french(), french('2', 'bonjour')])
        self.assertEqual(len(data['groups']), 2)
        self.assertEqual([g['available'] for g in data['groups']], [1, 1])
        self.assertEqual(data['coverage']['english']['incomplete'], 1)
        self.assertEqual(len(data['french']), 1)
        self.assertEqual(data['french'][0]['id'], 'fr:1')
        self.assertEqual(data['french'][0]['meaning'], '')
        self.assertEqual(data['french'][0]['explanationFr'], '')
        self.assertEqual(data['coverage']['french']['duplicates'], 1)

    def test_french_different_meanings_and_empty_inputs(self):
        data = module.build([], [french(), french('2', **{'translation': 'good morning'}), french('3', **{'translation': ''})])
        self.assertEqual(data['groups'], [])
        self.assertEqual(len(data['french']), 2)
        self.assertEqual(data['coverage']['french']['incomplete'], 1)

    def test_french_topics_preserve_ids_and_track_coverage(self):
        rows = [french(group='Greetings'), french('2', word='chat', group='Animals', translation='cat'),
                french('3', group='Greetings'), french('4', group='Animals', translation='')]
        data = module.build([], rows)
        groups = data['frenchGroups']
        self.assertEqual([g['title'] for g in groups], ['Greetings', 'Animals'])
        self.assertEqual([g['available'] for g in groups], [1, 1])
        self.assertEqual(groups[0]['duplicates'], 1)
        self.assertEqual(groups[1]['incomplete'], 1)
        self.assertEqual([c['id'] for c in data['french']], ['fr:1', 'fr:2'])
        self.assertEqual([c['groupId'] for c in data['french']], [g['id'] for g in groups])
        reordered = module.build([], list(reversed(rows[:2])))
        self.assertEqual({g['title']: g['id'] for g in groups},
                         {g['title']: g['id'] for g in reordered['frenchGroups']})
        for group in groups:
            self.assertEqual(group['total'], group['available'] + group['incomplete'] + group['duplicates'])
        self.assertEqual(module.build([], [french()])['frenchGroups'][0]['title'], 'Beginner French')
        with self.assertRaisesRegex(ValueError, 'missing group'):
            module.build([], [french(group='')])

    def test_optional_pronunciation_and_dictionary_urls(self):
        card = module.build([english(ipa='həˈləʊ')], [])['english'][0]
        self.assertEqual(card['ipa'], 'həˈləʊ')
        row = french(ipa='bɔ̃ʒuʁ', dictionaryUrl='https://www.larousse.fr/dictionnaires/francais/bonjour/10161')
        card = module.build([], [row])['french'][0]
        self.assertEqual(card['ipa'], 'bɔ̃ʒuʁ')
        self.assertEqual(card['dictionaryUrl'], row['dictionaryUrl'])
        for url in ('javascript:alert(1)', 'https://example.com/bonjour', 'https://www.larousse.fr.evil.test/dictionnaires/francais/bonjour'):
            with self.assertRaises(ValueError):
                module.build([], [french(dictionaryUrl=url)])

    def test_csv_rejects_duplicates_missing_columns_and_broken_rows(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'words.csv'
            for text in ['id,word\n1,hello\n1,bye\n', 'word\nhello\n', 'id,word\n1,hello,extra\n', 'id,word\n0,hello\n', 'id,word,word\n1,hello,bye\n']:
                path.write_text(text, encoding='utf-8')
                with self.assertRaises(ValueError):
                    module.read_rows(path, {'id', 'word'})
            path.write_text('id,word\n1,"hello, friend"\n', encoding='utf-8')
            self.assertEqual(module.read_rows(path, {'id', 'word'})[0]['word'], 'hello, friend')

    def test_public_samples_are_small_and_complete(self):
        root = Path(__file__).resolve().parents[1] / 'data' / 'samples'
        en = module.read_rows(root / 'english-terms.csv', module.EN_FIELDS)
        fr = module.read_rows(root / 'french-candidates.csv', module.FR_FIELDS)
        data = module.build(en, fr)
        self.assertEqual(len(data['groups']), 3)
        self.assertEqual(len(data['frenchGroups']), 3)
        self.assertLessEqual(len(en), 10)
        self.assertGreater(len(fr), 0)
        self.assertLessEqual(len(fr), 10)
        self.assertTrue(all(3 <= group['available'] <= 4 for group in data['groups']))
        self.assertEqual(len(data['english']), len(en))
        self.assertEqual(len(data['french']), len(fr))
        self.assertTrue(all(card['groupId'] in {g['id'] for g in data['frenchGroups']} for card in data['french']))
        for language in ('english', 'french'):
            self.assertTrue(all(card.get('ipa') for card in data[language]))
            self.assertEqual(len(data[language]), len({card['id'] for card in data[language]}))
            coverage = data['coverage'][language]
            self.assertEqual(coverage['total'], coverage['available'] + coverage['incomplete'] + coverage['duplicates'])

    def test_cli_accepts_a_directory_and_independent_csv_inputs(self):
        with tempfile.TemporaryDirectory(prefix='dictionary sources ') as directory:
            root = Path(directory)
            sources = [(root / 'english-terms.csv', english(unit='Custom group')),
                       (root / 'french-candidates.csv', french(word='merci', translation='thank you'))]
            for path, row in sources:
                with path.open('w', encoding='utf-8', newline='') as output:
                    writer = csv.DictWriter(output, fieldnames=list(row))
                    writer.writeheader()
                    writer.writerow(row)
            output = root / 'build' / 'dictionary.js'
            for arguments in [
                ['--data-dir', str(root)],
                ['--english-csv', str(sources[0][0]), '--french-csv', str(sources[1][0])],
            ]:
                with redirect_stdout(io.StringIO()):
                    module.main(arguments + ['--output', str(output)])
                text = output.read_text(encoding='utf-8').split('export const dictionaries = ', 1)[1]
                data = json.loads(text.removesuffix(';\n'))
                self.assertEqual(data['groups'][0]['title'], 'Custom group')
                self.assertEqual(data['french'][0]['prompt'], 'merci')
            previous = output.read_bytes()
            with self.assertRaises(SystemExit), redirect_stderr(io.StringIO()):
                module.main(['--data-dir', str(root / 'missing'), '--output', str(output)])
            self.assertEqual(output.read_bytes(), previous)
            input_bytes = sources[0][0].read_bytes()
            with self.assertRaises(SystemExit), redirect_stderr(io.StringIO()):
                module.main(['--data-dir', str(root), '--output', str(sources[0][0])])
            self.assertEqual(sources[0][0].read_bytes(), input_bytes)


if __name__ == '__main__':
    unittest.main()
