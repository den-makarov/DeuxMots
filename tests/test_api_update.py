import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import dictionary
import install_api
import package_api


class UpdateTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.target = self.root / 'deuxmots-api'
        self.releases = self.root / 'releases'
        inputs = dictionary.ROOT / 'data/samples'
        with dictionary.connect(self.root / 'db') as db:
            dictionary.bootstrap(db, 'samples', inputs)
            dictionary.publish(db, 'samples', inputs, self.releases)
        self.bundle = self.root / 'update.pyz'
        self.server = self.root / 'server'
        self.package('exit 0')
        system = patch.object(install_api, 'systemctl')
        self.system = system.start()
        self.addCleanup(system.stop)

    def package(self, behavior):
        self.server.write_text('#!/bin/sh\n' + behavior + '\n')
        package_api.build(self.releases, 'samples', self.bundle, self.server)

    def update(self, failure=None):
        with ZipFile(self.bundle) as package, patch.object(install_api, 'ready', side_effect=failure):
            install_api.install(self.root, package)

    def test_only_current_api_files_and_reject_modified_install(self):
        self.update()
        self.update()
        self.assertEqual(len(list(self.target.rglob('release.json'))), 1)
        self.assertFalse(list(self.target.rglob('static.tar')))
        self.assertFalse(list(self.target.rglob('dictionaries.generated.js')))
        (self.target / 'notes').write_text('keep')
        self.system.reset_mock()
        with self.assertRaisesRegex(ValueError, 'local changes'):
            self.update()
        self.system.assert_not_called()
        self.assertEqual((self.target / 'notes').read_text(), 'keep')

    def test_failed_restart_restores_original_tree(self):
        self.update()
        before = self.target.stat().st_ino
        with self.assertRaisesRegex(RuntimeError, 'failed'):
            self.update(RuntimeError('failed'))
        self.assertEqual(self.target.stat().st_ino, before)
        self.assertFalse((self.root / '.deuxmots-previous').exists())
        self.system.assert_called_with('start', install_api.SERVICE)

    def test_python_service_moves_to_go_and_returns_if_it_fails(self):
        unit = self.root / '.config/systemd/user' / install_api.SERVICE
        unit.parent.mkdir(parents=True)
        python = install_api.PYTHON_UNIT.replace(b'8001', b'8000')
        self.assertIn(b'/usr/bin/python3 -B -u scripts/api_server.py --releases releases', python)
        unit.write_bytes(python)
        self.target.mkdir()
        release = (self.releases / 'current').read_text()
        folder = self.target / 'releases' / release
        folder.mkdir(parents=True)
        (self.target / 'releases/current').write_text(release)
        (folder / 'release.json').write_bytes((self.releases / release / 'release.json').read_bytes())
        (self.target / '.installed.json').write_text(json.dumps(install_api.inventory(self.target)))
        with self.assertRaisesRegex(RuntimeError, 'failed'):
            self.update(RuntimeError('failed'))
        self.assertEqual(unit.read_bytes(), python)
        self.assertFalse((self.target / 'deuxmots-server').exists())
        self.update()
        self.assertEqual(unit.read_bytes(), install_api.UNIT.replace(b'8001', b'8000'))
        self.assertTrue((self.target / 'deuxmots-server').stat().st_mode & 0o100)

    def test_server_that_cannot_run_leaves_the_service_alone(self):
        self.update()
        self.package('exit 1')
        self.system.reset_mock()
        with self.assertRaises(subprocess.CalledProcessError):
            self.update()
        self.system.assert_not_called()

    def test_wrong_collection_cannot_be_packaged(self):
        with self.assertRaisesRegex(ValueError, 'Collection'):
            package_api.build(self.releases, 'other', self.bundle, self.server)

    def test_versioned_install_keeps_custom_port_through_migration_and_update(self):
        name = 'deuxmots-api-12345678'
        original = install_api.UNIT.replace(b'%h/deuxmots-api', b'%h/' + name.encode())
        legacy = {name: {'files': {install_api.SERVICE: hashlib.sha256(original).hexdigest()}}}
        unit = self.root / '.config/systemd/user' / install_api.SERVICE
        unit.parent.mkdir(parents=True)
        unit.write_bytes(original.replace(b'8001', b'8000'))
        release = (self.releases / 'current').read_text()
        with ZipFile(self.bundle) as package, patch.object(install_api, 'ready') as ready:
            with patch.object(package, 'read', return_value=json.dumps(legacy)):
                install_api.install(self.root, package)
            ready.assert_called_once_with(release, 8000)
            self.assertEqual(unit.read_bytes(), install_api.UNIT.replace(b'8001', b'8000'))
            ready.reset_mock()
            install_api.install(self.root, package)
            ready.assert_called_once_with(release, 8000)

    def test_unsupported_unit_edits_do_not_stop_service(self):
        unit = self.root / '.config/systemd/user' / install_api.SERVICE
        unit.parent.mkdir(parents=True)
        for change in (b'0', b'65536', b'8000 --extra', b'8000\nEnvironment=TEST=1'):
            edited = install_api.UNIT.replace(b'8001', change)
            unit.write_bytes(edited)
            with self.assertRaisesRegex(ValueError, 'Unrecognized'):
                self.update()
            self.system.assert_not_called()
            self.assertEqual(unit.read_bytes(), edited)

    def test_explicit_http_port_updates_service_and_readiness_check(self):
        self.update()
        with ZipFile(self.bundle) as package, patch.object(install_api, 'ready') as ready:
            install_api.install(self.root, package, 8000)
            ready.assert_called_once_with((self.releases / 'current').read_text(), 8000)
            unit = self.root / '.config/systemd/user' / install_api.SERVICE
            self.assertEqual(unit.read_bytes(), install_api.UNIT.replace(b'8001', b'8000'))
