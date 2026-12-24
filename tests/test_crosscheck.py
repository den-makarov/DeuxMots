import bz2
import io
from pathlib import Path
import sqlite3
import sys
import tarfile
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import crosscheck


def tei(head, quote):
    return f'''<TEI xmlns="http://www.tei-c.org/ns/1.0"><entry><form><orth>{head}</orth></form>
        <sense><cit><quote>{quote}</quote></cit></sense></entry></TEI>'''.encode()


class CrossCheckTests(unittest.TestCase):
    def test_build_and_match_both_directions(self):
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            texts = {'eng': '1\teng\tI waited for the bus.\n', 'fra': "2\tfra\tJ'ai attendu le bus.\n",
                     'rus': '3\trus\tЯ ждал автобус.\n', 'fra-links': '1\t2\n', 'rus-links': '1\t3\n'}
            for key, text in texts.items():
                (folder / f'{key}.bz2').write_bytes(bz2.compress(text.encode()))
            for key, pair in {'eng-fra': ('wait', 'attendre'), 'fra-eng': ('patienter', 'wait')}.items():
                with tarfile.open(folder / f'{key}.tar.xz', 'w:xz') as archive:
                    data = tei(*pair)
                    member = tarfile.TarInfo(f'{key}/{key}.tei')
                    member.size = len(data)
                    archive.addfile(member, io.BytesIO(data))
            crosscheck.build(folder, folder / 'test.db')
            db = sqlite3.connect(folder / 'test.db')
            self.addCleanup(db.close)
            db.row_factory = sqlite3.Row
            found = {row['french']: row['matches'] for row in crosscheck.freedict(db, 'wait', 'attendre')}
            self.assertEqual(found, {'attendre': True, 'patienter': False})
            pair, = crosscheck.tatoeba(db, 'wait for', 'attendre')
            self.assertEqual((pair['source'], pair['russian'], pair['matches']), ('tatoeba:1-2', 'Я ждал автобус.', True))
            self.assertFalse(crosscheck.tatoeba(db, 'wait for', 'manger')[0]['matches'])

    def test_plain_removes_articles_and_placeholders(self):
        self.assertEqual(crosscheck.plain('to die of something'), 'die of')
        self.assertEqual(crosscheck.options('la voiture ; l’auto'), ['voiture', 'auto'])


if __name__ == '__main__':
    unittest.main()
