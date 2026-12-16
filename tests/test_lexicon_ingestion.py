import gzip
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import stage_lexicon as stage
import download_lexicon as download


class IngestionTests(unittest.TestCase):
    def test_corrupt_archive_never_publishes_staging_or_report(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'downloads').mkdir()
            compressed = gzip.compress(b'{"word":"fixture","lang_code":"en","senses":[]}\n')
            path = root / 'downloads/en.jsonl.gz'
            path.write_bytes(compressed[:-5])
            with patch.object(stage, 'SOURCES', {'en': {'bytes': path.stat().st_size}}):
                with self.assertRaises(EOFError):
                    stage.stage(root, 'en')
            self.assertFalse((root / 'staging/jsonl/en.jsonl').exists())
            self.assertFalse((root / 'en-source-report.json').exists())

    def test_staging_preserves_raw_selected_entries_and_counts_actual_fields(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'downloads').mkdir()
            entries = [
                {'word': 'fixture', 'lang_code': 'en', 'pos': 'noun', 'senses': [{'glosses': ['test'], 'examples': [{'text': 'Synthetic fixture.'}]}], 'sounds': [{'ipa': 'test', 'audio': 'test.ogg'}], 'metadata': 'retained'},
                {'word': 'fixture', 'lang_code': 'fr', 'senses': [], 'forms': [{'form': 'test'}]},
                {'word': 'excluded', 'lang_code': 'de', 'senses': []}]
            raw = b''.join((json.dumps(entry) + '\n').encode() for entry in entries)
            path = root / 'downloads/en.jsonl.gz.part'
            path.write_bytes(gzip.compress(raw))
            specs = {'en': {'url': 'test', 'etag': 'test', 'bytes': path.stat().st_size}}
            with patch.object(stage, 'SOURCES', specs), patch('builtins.print'):
                report = stage.stage(root, 'en')
            self.assertEqual(report['scannedEntries'], 3)
            self.assertEqual(report['wordLanguages']['en']['examples'], 1)
            self.assertEqual(report['wordLanguages']['en']['entriesWithIPA'], 1)
            self.assertEqual(report['wordLanguages']['fr']['entriesWithForms'], 1)
            staged = root / 'staging/jsonl/en.jsonl'
            self.assertIn(b'"metadata": "retained"', staged.read_bytes())
            self.assertNotIn(b'excluded', staged.read_bytes())
            self.assertEqual(report['stagedSha256'], hashlib.sha256(staged.read_bytes()).hexdigest())
            self.assertTrue((root / 'downloads/en.jsonl.gz').exists())

    def test_range_resume_validates_content_range(self):
        class Response:
            status = 206
            headers = {'Content-Range': 'bytes 2-4/5'}
            def __enter__(self): return self
            def __exit__(self, *args): pass
            def read(self, size):
                value = getattr(self, 'value', b'cde')
                self.value = b''
                return value
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'range'
            path.write_bytes(b'ab')
            with patch.object(download, 'SOURCES', {'en': {'url': 'https://example.org', 'etag': 'test', 'bytes': 5}}), patch.object(download, 'urlopen', return_value=Response()) as request:
                download.fetch_block(('en', 0, 4, path))
            self.assertEqual(path.read_bytes(), b'abcde')
            self.assertEqual(request.call_args[0][0].headers['Range'], 'bytes=2-4')


if __name__ == '__main__':
    unittest.main()
