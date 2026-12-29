"""Install, update and roll back accounts with the real server. Only systemd is imitated."""
import json
import os
from pathlib import Path
import shutil
import signal
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
from urllib.error import HTTPError, URLError
from urllib.request import urlopen
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import dictionary
import install_api
import package_api

SERVER = os.environ.get('DEUXMOTS_SERVER')


class Systemd:
    """Run the main service as systemd would. Record the state of the backup timer."""

    def __init__(self, home):
        self.home, self.process, self.timer = home, None, False

    def __call__(self, action, *args, check=True):
        if args and args[-1] == install_api.BACKUP_TIMER:
            self.timer = action == 'enable'
        elif action in ('start', 'enable'):
            self.start()
        elif action in ('stop', 'disable') and self.process:
            self.process.terminate()
            self.process.wait(15)
            self.process = None
        elif action == 'is-active' and self.process.poll() is not None:
            raise subprocess.CalledProcessError(3, 'is-active')

    def start(self):
        text = (self.home / '.config/systemd/user' / install_api.SERVICE).read_text().replace('%h', str(self.home))
        values = dict(line.split('=', 1) for line in text.splitlines() if '=' in line)
        environment = dict(os.environ)
        if 'EnvironmentFile' in values:
            environment.update(line.split('=', 1) for line in Path(values['EnvironmentFile']).read_text().splitlines())
        self.process = subprocess.Popen(values['ExecStart'].split(), cwd=values['WorkingDirectory'], env=environment,
                                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


@unittest.skipUnless(SERVER, 'Run through make server-check')
class AccountsInstallTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.home = root / 'home'
        self.home.mkdir()
        self.releases = root / 'releases'
        payload = dictionary.inventory(dictionary.ROOT / 'data/samples')[1]
        dictionary.write_release(self.releases, 'samples', 'test', payload, [], {}, 'Notices', {})
        self.bundle = root / 'update.pyz'
        self.package(SERVER)
        with socket.socket() as probe:
            probe.bind(('127.0.0.1', 0))
            self.port = probe.getsockname()[1]
        self.systemd = Systemd(self.home)
        self.addCleanup(self.systemd, 'stop')
        patcher = patch.object(install_api, 'systemctl', self.systemd)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.unit = self.home / '.config/systemd/user' / install_api.SERVICE
        self.database = self.home / install_api.DATABASE
        self.settings = self.home / install_api.SETTINGS
        self.settings.parent.mkdir(parents=True)
        self.write(self.settings, 'DEUXMOTS_BASE_URL=https://words.example.org\nDEUXMOTS_GOOGLE_CLIENT_ID=id\n'
                                  'DEUXMOTS_GOOGLE_CLIENT_SECRET=secret\n')
        self.write(self.home / install_api.DEMO_GROUPS, (dictionary.ROOT / 'data/samples/demo-groups.txt').read_text())

    def write(self, path, text):
        path.write_text(text)
        path.chmod(0o600)

    def package(self, server):
        package_api.build(self.releases, 'samples', self.bundle, server)

    def update(self, accounts=None):
        with ZipFile(self.bundle) as package:
            install_api.install(self.home, package, self.port, accounts)

    def admin(self, *args):
        return subprocess.run([str(self.home / 'deuxmots-api/deuxmots-server'), 'admin', '--db', str(self.database), *args],
                              check=True, capture_output=True, text=True).stdout

    def viewer(self):
        for attempt in range(50):  # A service that was just started needs a moment.
            try:
                with urlopen(f'http://127.0.0.1:{self.port}/api/v1/catalog') as response:
                    return json.load(response).get('viewer')
            except URLError:
                time.sleep(0.1)
        self.fail('The service is not running')

    def backups(self):
        return sorted((self.home / install_api.BACKUPS).glob('users-*.sqlite'))

    def test_turn_on_update_and_turn_off(self):
        self.update()
        self.assertIsNone(self.viewer())
        self.assertFalse(self.systemd.timer)
        self.update(accounts=True)
        self.assertEqual(self.viewer(), 'guest')
        self.assertIn(b'--host 127.0.0.1', self.unit.read_bytes())
        self.assertTrue(self.systemd.timer)
        self.assertEqual(self.database.stat().st_mode & 0o777, 0o600)
        self.admin('invite', 'learner@example.org')
        self.update()  # A normal update keeps accounts on and saves a copy first.
        self.assertEqual(self.viewer(), 'guest')
        self.assertEqual(len(self.backups()), 1)
        self.assertIn('learner@example.org', self.admin('list-users'))
        with urlopen(f'http://127.0.0.1:{self.port}/account') as response:
            self.assertIn(b'Continue with Google', response.read())
        with self.assertRaises(HTTPError) as refused:
            urlopen(f'http://127.0.0.1:{self.port}/release.json')
        refused.exception.close()
        self.update(accounts=False)
        self.assertIsNone(self.viewer())
        self.assertTrue(self.systemd.timer)  # It also deletes personal data after 30 days.
        self.assertIn('learner@example.org', self.admin('list-users'))

    def test_daily_backup_command_works_as_written(self):
        self.update(accounts=True)
        text = (self.unit.parent / 'deuxmots-backup.service').read_text().replace('%h', str(self.home))
        command = next(line.removeprefix('ExecStart=') for line in text.splitlines() if line.startswith('ExecStart='))
        subprocess.run(command.split(), check=True, capture_output=True)
        self.assertEqual(len(self.backups()), 1)
        self.admin('verify-backup', str(self.backups()[0]))

    def test_wrong_settings_do_not_stop_the_service(self):
        self.update()
        running = self.systemd.process.pid
        good = self.settings.read_text()
        for bad in (good.replace('https', 'http'), good.replace('id\n', '"id"\n'), 'DEUXMOTS_BASE_URL=https://words.example.org\n'):
            self.write(self.settings, bad)
            with self.assertRaises((ValueError, subprocess.CalledProcessError)):
                self.update(accounts=True)
        self.write(self.settings, good)
        self.settings.chmod(0o644)
        with self.assertRaisesRegex(ValueError, 'chmod 600'):
            self.update(accounts=True)
        self.settings.unlink()
        with self.assertRaisesRegex(ValueError, 'Accounts need'):
            self.update(accounts=True)
        self.assertEqual(self.systemd.process.pid, running)
        self.assertIsNone(self.viewer())
        self.assertFalse(self.database.exists())

    def test_failed_update_after_a_migration_restores_program_and_data(self):
        self.update(accounts=True)
        self.admin('invite', 'learner@example.org')
        installed = install_api.inventory(self.home / 'deuxmots-api')

        def upgrade_then_fail(*_):
            self.systemd('stop')
            with sqlite3.connect(self.database) as database:
                database.execute('CREATE TABLE future (id INTEGER)')
                database.execute('PRAGMA user_version = 99')
            database.close()
            raise RuntimeError('failed')

        with patch.object(install_api, 'check_guest_access', upgrade_then_fail), self.assertRaisesRegex(RuntimeError, 'failed'):
            self.update()
        self.assertEqual(install_api.inventory(self.home / 'deuxmots-api'), installed)
        self.assertEqual(self.viewer(), 'guest')
        self.assertTrue(self.systemd.timer)
        self.assertEqual(install_api.schema(self.database), 1)
        self.assertIn('learner@example.org', self.admin('list-users'))

    def test_previous_program_starts_even_if_data_cannot_be_returned(self):
        self.update(accounts=True)
        real = subprocess.run

        def run(command, **options):
            return real(['false'], **options) if 'restore' in command else real(command, **options)

        with patch.object(install_api, 'check_guest_access', side_effect=RuntimeError('failed')), \
                patch.object(install_api, 'schema', side_effect=[1, sqlite3.OperationalError('unreadable')]), \
                patch.object(install_api.subprocess, 'run', run), self.assertRaisesRegex(RuntimeError, 'failed'):
            self.update()
        self.assertEqual(self.viewer(), 'guest')

    def test_failed_first_switch_returns_to_the_open_app(self):
        self.update()
        with patch.object(install_api, 'check_guest_access', side_effect=RuntimeError('failed')), self.assertRaises(RuntimeError):
            self.update(accounts=True)
        self.assertIsNone(self.viewer())
        self.assertFalse(self.systemd.timer)
        self.assertFalse((self.unit.parent / install_api.BACKUP_TIMER).exists())

    def test_failed_timer_is_undone(self):
        self.update()
        timer = self.unit.parent / install_api.BACKUP_TIMER

        def failing(action):
            def systemctl(*args, check=True):
                if args[0] == action and args[-1] == install_api.BACKUP_TIMER and check:
                    raise subprocess.CalledProcessError(1, 'systemctl')
                self.systemd(*args, check=check)
            return patch.object(install_api, 'systemctl', systemctl)

        with failing('enable'), self.assertRaises(subprocess.CalledProcessError):
            self.update(accounts=True)
        self.assertIsNone(self.viewer())
        self.assertFalse(timer.exists())

    def assert_returned(self, installed, viewer='guest'):
        self.assertEqual(install_api.inventory(self.home / 'deuxmots-api'), installed)
        self.assertEqual(self.viewer(), viewer)
        self.assertEqual(sorted(p.name for p in self.home.glob('.deuxmots-*')), [])

    def new_version(self):
        """Package a release that differs from the installed one and return the installed files."""
        installed = install_api.inventory(self.home / 'deuxmots-api')
        payload = dictionary.inventory(dictionary.ROOT / 'data/samples')[1]
        dictionary.write_release(self.releases, 'samples', 'test-2', payload, [], {}, 'Other notices', {})
        self.package(SERVER)
        return installed

    def test_recovery_continues_when_steps_fail(self):
        self.update(accounts=True)
        installed = self.new_version()
        broken = False

        def systemctl(*args, check=True):
            if broken and args[0] == 'daemon-reload' and check:
                raise subprocess.CalledProcessError(1, 'systemctl')
            self.systemd(*args, check=check)

        def fail(*_):
            nonlocal broken
            broken = True
            raise RuntimeError('failed')

        class Closed:
            def write(self, _):
                raise BrokenPipeError

            flush = write

        with patch.object(install_api, 'systemctl', systemctl), patch.object(install_api, 'check_guest_access', fail), \
                patch.object(sys, 'stderr', Closed()), self.assertRaisesRegex(RuntimeError, 'failed'):
            self.update()
        self.assert_returned(installed)
        self.assertTrue(self.systemd.timer)
        self.update()  # A failed update does not block the next one.
        self.assertNotEqual(install_api.inventory(self.home / 'deuxmots-api'), installed)

    def killed(self, moment, accounts=None):
        """Stop an update without any recovery, as a power loss does."""
        rename, write = Path.rename, install_api.write_file

        def renaming(path, target):
            if moment == 'between renames' and path.name == 'app':
                raise KeyboardInterrupt
            return rename(path, target)

        def writing(path, content):
            if moment == 'before the service file' and path == self.unit:
                raise KeyboardInterrupt
            write(path, content)

        failing = KeyboardInterrupt if moment == 'before the check' else None
        with patch.object(Path, 'rename', renaming), patch.object(install_api, 'write_file', writing), \
                patch.object(install_api, 'check_guest_access', side_effect=failing), \
                patch.object(install_api, 'roll_back'), self.assertRaises(KeyboardInterrupt):
            self.update(accounts)

    def interrupted(self, moment):
        self.killed(moment)
        self.systemd('stop')  # The computer lost power.
        self.assertTrue((self.home / install_api.RECORD).exists())

    def test_unused_new_version_is_undone(self):
        self.update(accounts=True)
        installed = self.new_version()
        self.interrupted('between renames')
        install_api.finish_interrupted_update(self.home)
        self.assert_returned(installed)
        self.interrupted('between renames')
        self.update()
        self.assertEqual(self.viewer(), 'guest')
        self.assertNotEqual(install_api.inventory(self.home / 'deuxmots-api'), installed)

    def test_installed_new_version_is_kept_with_its_data(self):
        self.update()
        for moment in ('before the service file', 'before the check'):
            with self.subTest(moment):
                installed = self.new_version()
                self.killed(moment, accounts=True)
                self.systemd('stop')
                if moment == 'before the check':
                    self.admin('invite', 'later@example.org')  # People used it after a restart.
                install_api.finish_interrupted_update(self.home)
                self.assertEqual(self.viewer(), 'guest' if moment == 'before the check' else None)
                self.assertEqual(list(self.home.glob('.deuxmots-*')), [])
                if moment == 'before the service file':
                    self.assertNotEqual(install_api.inventory(self.home / 'deuxmots-api'), installed)
        self.update()  # A plain update keeps accounts on.
        self.assertEqual(self.viewer(), 'guest')
        self.assertIn(b'--host 127.0.0.1', self.unit.read_bytes())
        self.assertIn('later@example.org', self.admin('list-users'))

    def test_interrupted_first_installation_keeps_its_choices(self):
        self.killed('before the check', accounts=True)
        self.systemd('stop')
        with ZipFile(self.bundle) as package:
            install_api.install(self.home, package)  # Neither the port nor accounts are given again.
        self.assertEqual(self.viewer(), 'guest')

    def test_failed_version_is_not_kept_if_recovery_is_interrupted(self):
        self.update(accounts=True)
        installed = self.new_version()

        def systemctl(*args, check=True):
            if args[0] == 'stop' and (self.home / install_api.PREVIOUS).exists():
                raise KeyboardInterrupt
            self.systemd(*args, check=check)

        with patch.object(install_api, 'check_guest_access', side_effect=RuntimeError('failed')), \
                patch.object(install_api, 'systemctl', systemctl), self.assertRaises(KeyboardInterrupt):
            self.update()
        self.systemd('stop')
        install_api.finish_interrupted_update(self.home)
        self.assert_returned(installed)

    def test_damaged_record_does_not_block_updates(self):
        self.update(accounts=True)
        installed = self.new_version()
        record = self.home / install_api.RECORD
        record.write_bytes(b'')
        self.systemd('stop')
        install_api.finish_interrupted_update(self.home)
        self.assert_returned(installed)
        for moment, kept in (('between renames', False), ('before the check', True)):
            with self.subTest(moment):
                self.interrupted(moment)
                record.write_bytes(b'')
                install_api.finish_interrupted_update(self.home)
                self.assertEqual(self.viewer(), 'guest')
                self.assertEqual(install_api.inventory(self.home / 'deuxmots-api') != installed, kept)

    def test_full_disk_during_recovery_still_starts_the_previous_version(self):
        self.update()
        installed = self.new_version()
        write, full = install_api.write_file, False

        def full_disk(path, content):
            if full and path == self.unit:
                raise OSError('No space left on device')
            write(path, content)

        def fail(*_):
            nonlocal full
            full = True
            raise RuntimeError('failed')

        with patch.object(install_api, 'write_file', full_disk), patch.object(install_api, 'ready', fail), \
                self.assertRaisesRegex(RuntimeError, 'failed'):
            self.update()
        self.assertIsNone(self.viewer())
        self.assertEqual(install_api.inventory(self.home / 'deuxmots-api'), installed)
        self.assertTrue((self.home / install_api.RECORD).exists())
        full = False
        install_api.finish_interrupted_update(self.home)
        self.assert_returned(installed, viewer=None)

    def test_stop_after_completion_keeps_the_new_version(self):
        self.update(accounts=True)
        installed = self.new_version()
        with patch.object(install_api, 'finish_update', side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            self.update()
        self.systemd('stop')
        install_api.finish_interrupted_update(self.home)
        self.assertNotEqual(install_api.inventory(self.home / 'deuxmots-api'), installed)
        self.assertEqual(list(self.home.glob('.deuxmots-*')), [])

    def test_stop_signal_returns_the_previous_version(self):
        self.update(accounts=True)
        installed = self.new_version()
        self.addCleanup(signal.signal, signal.SIGTERM, signal.signal(signal.SIGTERM, install_api.stopped))
        with patch.object(install_api, 'check_guest_access', lambda _: os.kill(os.getpid(), signal.SIGTERM)), \
                self.assertRaisesRegex(RuntimeError, 'SIGTERM'):
            self.update()
        self.assert_returned(installed)

    def test_half_written_service_file_is_cleaned_up(self):
        self.update()
        write = install_api.write_file

        def full_disk(path, content):
            if path.name == 'deuxmots-backup.service':
                write(path, content)
                raise OSError('No space left on device')
            write(path, content)

        with patch.object(install_api, 'write_file', full_disk), self.assertRaisesRegex(OSError, 'space'):
            self.update(accounts=True)
        self.assertIsNone(self.viewer())
        self.assertFalse((self.unit.parent / 'deuxmots-backup.service').exists())
        self.update(accounts=True)
        self.assertEqual(self.viewer(), 'guest')

    @unittest.skipUnless(shutil.which('systemd-analyze'), 'Needs systemd')
    def test_systemd_accepts_the_service_files(self):
        self.update(accounts=True)
        folder = self.home / 'units'
        folder.mkdir()
        for name in (install_api.SERVICE, *install_api.BACKUP_UNITS):
            (folder / name).write_text((self.unit.parent / name).read_text().replace('%h', str(self.home)))
        result = subprocess.run(['systemd-analyze', 'verify', *map(str, folder.iterdir())], capture_output=True, text=True)
        self.assertEqual((result.returncode, [line for line in result.stderr.splitlines() if str(folder) in line]), (0, []), result.stderr)

    def test_edited_backup_unit_is_kept(self):
        self.update(accounts=True)
        timer = self.unit.parent / install_api.BACKUP_TIMER
        timer.write_text('edited')
        with self.assertRaisesRegex(ValueError, 'Unrecognized'):
            self.update()
        self.assertEqual(timer.read_text(), 'edited')
        self.assertEqual(self.viewer(), 'guest')


if __name__ == '__main__':
    unittest.main()
