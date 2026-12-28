import copy
import csv
import json
import socket
import ssl
from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path
import sys
import tempfile
import tarfile
import threading
import unittest
from functools import partial
from http.server import ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.request import urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import dictionary as d
from build_about import app_version
from api_server import ReleaseHandler
from server import AppHandler


class MigrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.db = d.connect(self.root / 'curated.sqlite')
        self.inputs = self.root / 'inputs'
        self.inputs.mkdir()
        for name in ('english-terms.csv', 'french-candidates.csv'):
            (self.inputs / name).write_bytes((d.ROOT / 'data/samples' / name).read_bytes())

    def tearDown(self):
        self.db.close()
        self.temp.cleanup()

    def add_rows(self, filename, transform):
        path = self.inputs / filename
        with path.open(newline='') as source:
            reader = csv.DictReader(source)
            fields, rows = reader.fieldnames, list(reader)
        transform(rows)
        with path.open('w', newline='') as output:
            writer = csv.DictWriter(output, fieldnames=fields)
            writer.writeheader()
            writer.writerows(rows)

    def test_inventory_retains_duplicates_incomplete_original_and_exact_payload(self):
        def english(rows):
            rows.extend([{**rows[0], 'id': '101'}, {**rows[0], 'id': '102', 'meaning': ''}])
        def french(rows):
            rows[0]['explanation fr'] = 'Dans cette phrase, original placeholder'
            rows.extend([{**rows[0], 'id': '101', 'group': 'Another topic'}, {**rows[0], 'id': '102', 'translation': ''}])
        self.add_rows('english-terms.csv', english)
        self.add_rows('french-candidates.csv', french)
        result = d.bootstrap(self.db, 'test', self.inputs)
        sources, baseline, _ = d.load(self.db, 'test')
        self.assertEqual(baseline, d.inventory(self.inputs)[1])
        for lang in ('en', 'fr'):
            self.assertEqual(result['languages'][lang]['rowsAudited'], 12)
            self.assertEqual(sources[lang]['rows'][-2]['publication'], 'duplicate')
            self.assertEqual(sources[lang]['rows'][-2]['aliasOf'], sources[lang]['rows'][0]['reference'])
            self.assertEqual(sources[lang]['rows'][-1]['publication'], 'incomplete')
            self.assertEqual(sources[lang]['rows'][0]['linguisticReview'], 'unreviewed')
            self.assertEqual(sources[lang]['text'].encode(), (self.inputs / sources[lang]['filename']).read_bytes())
        self.assertEqual(baseline['french'][0]['explanationFr'], '')
        self.assertIn('original placeholder', sources['fr']['rows'][0]['cells']['explanation fr'])

    def decision(self):
        _, baseline, revision = d.load(self.db, 'test')
        card = baseline['english'][0]
        sense = {'glosses': ['Synthetic test detail']}
        entry = {'word': card['prompt'], 'lang_code': 'en', 'pos': 'test-pos', 'senses': [sense]}
        snapshot = {'identity': 'test-only'}
        return dict(evidence={'entry': entry, 'sense': sense, 'snapshot': snapshot}, alignmentReason='Explicit synthetic alignment', card=card['id'], field='details', value='Synthetic test detail', snapshot=d.digest(d.encoded(snapshot)),
            edition='en', entry=d.digest(d.encoded(entry)), sense=d.digest(d.encoded(sense)), partOfSpeech='test-pos', wordForm=card['prompt'],
            scope='alternative', source='https://example.org/test', original='Synthetic test detail', reviewer='test',
            date='2026-12-15', reason='Synthetic fixture', license='test-only', attribution='Test fixture',
            decision='accepted', reuse='accepted', baselineRevision=revision)

    def test_drift_and_review_alignment_fail_closed(self):
        d.bootstrap(self.db, 'test', self.inputs)
        decision = self.decision()
        file = self.root / 'decision.json'
        invalid = copy.deepcopy(decision)
        invalid['wordForm'] = 'wrong form'
        file.write_text(json.dumps(invalid))
        with self.assertRaises(ValueError):
            d.accept(self.db, 'test', file)
        file.write_text(json.dumps(decision))
        d.accept(self.db, 'test', file)
        self.add_rows('english-terms.csv', lambda rows: rows[0].update(meaning='Changed'))
        self.assertFalse(d.changes(self.db, 'test', self.inputs)['payloadEqual'])
        with self.assertRaises(ValueError):
            d.publish(self.db, 'test', self.inputs, self.root / 'releases')
        with self.assertRaises(ValueError):
            d.bootstrap(self.db, 'test', self.inputs, sync=True)

    def test_release_reproducibility_api_parity_isolation_and_static_rollback(self):
        d.bootstrap(self.db, 'test', self.inputs)
        releases = self.root / 'releases'
        first = d.publish(self.db, 'test', self.inputs, releases)
        second = d.publish(self.db, 'test', self.inputs, releases)
        self.assertEqual(first['release'], second['release'])
        root = releases / first['release']
        envelope = d.verify_release(root)
        self.assertEqual(envelope['data'], d.load(self.db, 'test')[1])
        static = (root / 'static/src/dictionaries.generated.js').read_text()
        self.assertEqual(json.loads(static.removeprefix('export const dictionaries = ').removesuffix(';\n')), envelope['data'])
        handler = partial(ReleaseHandler, directory=str(root / 'static'), releases=releases)
        server = ThreadingHTTPServer(('127.0.0.1', 0), handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f'http://127.0.0.1:{server.server_port}'
        try:
            logs = StringIO()
            with redirect_stderr(logs):
                for _ in range(2):
                    with socket.create_connection(server.server_address, timeout=2) as client:
                        with self.assertRaises((ssl.SSLError, ConnectionResetError)):
                            ssl.create_default_context().wrap_socket(client, server_hostname='localhost')
            self.assertEqual(logs.getvalue().count('HTTPS probe'), 1)
            self.assertNotIn('Bad request', logs.getvalue())
            self.assertNotIn('\\x16', logs.getvalue())
            with urlopen(base + '/apple-touch-icon-precomposed.png') as response:
                self.assertEqual(response.read(), (d.ROOT / 'apple-touch-icon.png').read_bytes())
            with urlopen(base + '/about.html') as response:
                page = response.read().decode()
            self.assertEqual(envelope['appVersion'], app_version())
            self.assertIn(f"<code>{app_version()}</code>", page)
            with tarfile.open(root / 'static.tar') as archive:
                self.assertEqual(page, archive.extractfile('deuxmots/about.html').read().decode())
            with urlopen(base + '/LICENSE') as response:
                self.assertEqual(response.read(), (d.ROOT / 'LICENSE').read_bytes())
            with urlopen(base + '/api/v1/catalog') as response:
                catalog = json.load(response)
            group = catalog['groups'][0]['id']
            with urlopen(base + f'/api/v1/groups/{group}/cards?release={first["release"]}') as response:
                cards = json.load(response)['cards']
            self.assertEqual(cards, [c for c in envelope['data']['english'] if c['groupId'] == group])
            for path, code in [('/api/v1/groups/x/cards', 400), ('/api/v1/groups/x/cards?release=' + '0' * 64, 410),
                               ('/curated.sqlite', 404), ('/release.json', 404), ('/data/private/english-terms.csv', 404)]:
                with self.assertRaises(HTTPError) as error:
                    urlopen(base + path)
                self.assertEqual(error.exception.code, code)
        finally:
            server.shutdown()
            server.server_close()
            thread.join()
        (root / 'static/index.html').write_text('tampered')
        with self.assertRaises(ValueError):
            d.verify_release(root)

    def test_accepted_details_and_audio_in_same_static_release(self):
        d.bootstrap(self.db, 'test', self.inputs)
        decision = self.decision()
        file = self.root / 'decision.json'
        file.write_text(json.dumps(decision))
        d.accept(self.db, 'test', file)
        asset = self.root / 'test.ogg'
        asset.write_bytes(b'OggS' + b'fixture')
        decision.update(field='audio', scope='primary', value=str(asset), sha256=d.digest(asset.read_bytes()), dialect='test', creator='test')
        file.write_text(json.dumps(decision))
        d.accept(self.db, 'test', file)
        releases = self.root / 'releases'
        result = d.publish(self.db, 'test', self.inputs, releases)
        root = releases / result['release']
        data = d.verify_release(root)['data']
        card = data['english'][0]
        self.assertEqual(card['details'][1]['scope'], 'alternative')
        self.assertEqual((root / 'static' / card['audio']['path']).read_bytes(), asset.read_bytes())
        self.assertIn('Test fixture', (root / 'static/THIRD_PARTY_NOTICES.md').read_text())
        extracted = self.root / 'rollback'
        with tarfile.open(root / 'static.tar') as archive:
            names = archive.getnames()
            self.assertTrue(all(name.startswith('deuxmots/') and '..' not in name for name in names))
            self.assertFalse(any('sqlite' in name or name.endswith('.csv') for name in names))
            archive.extractall(extracted)
        server = ThreadingHTTPServer(('127.0.0.1', 0), partial(AppHandler, directory=str(extracted / 'deuxmots')))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f'http://127.0.0.1:{server.server_port}'
        try:
            with urlopen(base + '/' + card['audio']['path']) as response:
                self.assertEqual(response.read(), asset.read_bytes())
            with urlopen(base + '/src/dictionaries.generated.js') as response:
                self.assertIn(b'Synthetic test detail', response.read())
            with self.assertRaises(HTTPError):
                urlopen(base + '/release-media.json')
        finally:
            server.shutdown()
            server.server_close()
            thread.join()


    def test_release_check_protects_card_ids(self):
        releases = self.root / 'releases'
        payload = d.inventory(self.inputs)[1]

        def write(data, accepted=()):
            return d.write_release(releases, 'test', 'r', data, [], {}, '', {}, accepted)

        first = write(payload)['release']
        added = copy.deepcopy(payload)
        added['english'].append({**payload['english'][0], 'id': 'en:999'})
        added['english'][0]['meaning'] = 'Better meaning'
        current = write(added)['release']
        self.assertNotEqual(first, current)
        changed = copy.deepcopy(added)
        changed['english'][0]['prompt'] = 'another word'
        removed = changed['french'].pop()['id']
        reworded = changed['english'][0]['id']
        for accepted in ((), (removed,), (reworded,)):
            with self.assertRaisesRegex(ValueError, 'accept-cards'):
                write(changed, accepted)
            self.assertEqual((releases / 'current').read_text(), current)
            self.assertEqual(len([p for p in releases.iterdir() if p.is_dir()]), 2)
        self.assertNotEqual(write(changed, (removed, reworded))['release'], current)

    def test_explicit_cutover_editorial_workflow_preserves_ids_and_source(self):
        d.bootstrap(self.db, 'test', self.inputs)
        sources, original, revision = d.load(self.db, 'test')
        decision = dict(expectedRevision=revision, decision='accepted', reviewer='test', date='2026-12-15', reason='Test')
        result = d.edit(self.db, 'test', 'cutover', decision, self.inputs)
        with self.assertRaises(ValueError):
            d.bootstrap(self.db, 'test', self.inputs, sync=True)
        first, second = original['groups'][:2]
        decision.update(expectedRevision=result['revision'], group=first['id'], title='Renamed')
        result = d.edit(self.db, 'test', 'group-rename', decision, self.inputs)
        self.assertEqual(d.working(self.db, 'test')[0]['groups'][0]['id'], first['id'])
        decision.update(expectedRevision=result['revision'], group=second['id'], card=original['english'][0]['id'])
        result = d.edit(self.db, 'test', 'membership-move', decision, self.inputs)
        decision.update(expectedRevision=result['revision'], values={'meaning': 'Explicit correction'})
        result = d.edit(self.db, 'test', 'card-correct', decision, self.inputs)
        self.assertEqual(d.working(self.db, 'test')[0]['english'][0]['meaning'], 'Explicit correction')
        decision.update(expectedRevision=result['revision'], value={**original['english'][0], 'id': 'en:999'})
        result = d.edit(self.db, 'test', 'card-add', decision, self.inputs)
        self.assertEqual(len(d.working(self.db, 'test')[0]['english']), 11)
        self.assertEqual(d.load(self.db, 'test')[0], sources)
        with self.assertRaises(ValueError):
            d.edit(self.db, 'test', 'card-add', decision, self.inputs)
        # CSVs are interchange only after cutover; publication uses audited database edits.
        (self.inputs / 'english-terms.csv').unlink()
        release = d.publish(self.db, 'test', self.inputs, self.root / 'releases')
        self.assertEqual(release['metrics']['languages']['en']['playable'], 11)


if __name__ == '__main__':
    unittest.main()
