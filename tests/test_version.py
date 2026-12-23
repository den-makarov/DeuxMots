from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from build_about import app_version


class VersionTests(unittest.TestCase):
    def test_release_and_development_versions(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'scripts').mkdir()
            (root / 'scripts/archive-commit.txt').write_text('a' * 40)
            for version in ('0.2', '0.2-dev', '1.2.3', '1.2.3-dev'):
                (root / 'VERSION').write_text(version + '\n')
                self.assertEqual(app_version(root), f'{version} - aaaaaaa')
            for version in ('dev', '0.2-dev-dev', '0.2-release', '0.2dev'):
                (root / 'VERSION').write_text(version)
                with self.assertRaises(ValueError):
                    app_version(root)
