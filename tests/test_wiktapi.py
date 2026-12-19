import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError, URLError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import dictionary as d
import wiktapi_enrich as w


class Response:
    def __init__(self, value):
        self.raw = json.dumps(value).encode()
    def __enter__(self):
        return self
    def __exit__(self, *args):
        pass
    def read(self, limit):
        return self.raw[:limit]


class SourceTests(unittest.TestCase):
    def test_schema_missing_and_retry_are_distinct(self):
        with patch.object(w, 'urlopen', return_value=Response({'word': 'fixture', 'edition': 'en', 'entries': [{'senses': []}]})):
            self.assertEqual(w.lookup('http://localhost')[0], 'found')
        with patch.object(w, 'urlopen', return_value=Response({'entries': 'bad'})):
            self.assertEqual(w.lookup('http://localhost')[0], 'invalid')
        with patch.object(w, 'urlopen', side_effect=HTTPError('url', 404, '', {}, None)) as request:
            self.assertEqual(w.lookup('http://localhost')[0], 'missing')
            self.assertEqual(request.call_count, 1)
        with patch.object(w, 'urlopen', side_effect=URLError('offline')) as request, patch.object(w.time, 'sleep'):
            self.assertEqual(w.lookup('http://localhost')[0], 'failed')
            self.assertEqual(request.call_count, 3)

    def test_checkpoint_resume_and_collection_isolation(self):
        with tempfile.TemporaryDirectory() as temporary:
            with d.connect(Path(temporary) / 'curated.sqlite') as db:
                d.bootstrap(db, 'samples', d.ROOT / 'data/samples')
                snapshot = {'codeRevision': w.PIN, 'schemaVersion': 4,
                            'dumps': {lang: {'source': 'test', 'sha256': 'a' * 64} for lang in ('en', 'fr')}}
                with patch.object(w, 'lookup', return_value=('missing', {'status': 404})) as lookup, patch('builtins.print'):
                    first = w.enrich(db, 'samples', 'http://127.0.0.1:3000', snapshot)
                    second = w.enrich(db, 'samples', 'http://127.0.0.1:3000', snapshot)
                self.assertEqual(lookup.call_count, 30)
                self.assertEqual(first, second)
                self.assertEqual(first['accepted'], 0)
                self.assertEqual(len(d.working(db, 'samples')[0]['english']), 10)
                with self.assertRaises(ValueError):
                    w.enrich(db, 'samples', 'https://wiktapi.dev', snapshot)


if __name__ == '__main__':
    unittest.main()
