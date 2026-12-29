"""Linux entry point for the self-contained DeuxMots API updater."""
import argparse
from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time
from urllib.error import HTTPError
from urllib.request import ProxyHandler, build_opener
from zipfile import ZipFile

SERVICE = 'deuxmots-api.service'
UNIT = b"""[Unit]
Description=DeuxMots LAN practice API

[Service]
WorkingDirectory=%h/deuxmots-api
ExecStart=%h/deuxmots-api/deuxmots-server --releases releases --host 0.0.0.0 --port 8001
Restart=on-failure
RestartSec=5
NoNewPrivileges=true

[Install]
WantedBy=default.target
"""
# The service installed up to v0.2 ran the Python server. It is replaced without losing its port.
PYTHON_UNIT = UNIT.replace(b'%h/deuxmots-api/deuxmots-server ', b'/usr/bin/python3 -B -u scripts/api_server.py ')
# With accounts, only a local HTTPS proxy can reach the server. Personal data and settings stay
# outside the application folder, which every update replaces.
SETTINGS = '.config/deuxmots/env'
DEMO_GROUPS = '.config/deuxmots/demo-groups.txt'
DATABASE = '.local/share/deuxmots/users.sqlite'
BACKUPS = '.local/share/deuxmots/backups'
ACCOUNTS_UNIT = UNIT.replace(b'--host 0.0.0.0', f'--host 127.0.0.1 --accounts-db %h/{DATABASE} --demo-groups %h/{DEMO_GROUPS}'.encode()
                             ).replace(b'[Service]\n', f'[Service]\nEnvironmentFile=%h/{SETTINGS}\nUMask=0077\n'.encode())
BACKUP_TIMER = 'deuxmots-backup.timer'
BACKUP_UNITS = {
    'deuxmots-backup.service': f"""[Unit]
Description=Back up DeuxMots user data

[Service]
Type=oneshot
UMask=0077
NoNewPrivileges=true
ExecStart=%h/deuxmots-api/deuxmots-server admin --db %h/{DATABASE} backup %h/{BACKUPS}
""".encode(),
    BACKUP_TIMER: b"""[Unit]
Description=Back up DeuxMots user data every day

[Timer]
OnCalendar=daily
Persistent=true

[Install]
WantedBy=timers.target
"""}
# An update keeps the previous application and a record of what to return until it is complete.
PREVIOUS = '.deuxmots-previous'
RECORD = '.deuxmots-update.json'
COMPLETE = b'complete'
STAGE = '.deuxmots-stage-'
STOP_SIGNALS = (signal.SIGTERM, signal.SIGHUP, signal.SIGINT)


def systemctl(*args, check=True):
    subprocess.run(['systemctl', '--user', *args], check=check)


def service_config(previous, legacy):
    """Read the port and the use of accounts. Allow no other change to a known service."""
    if previous is None:
        return 8001, False
    match = re.search(rb' --port ([1-9][0-9]{0,4})\n', previous)
    if match and int(match[1]) <= 65535:
        standard = previous[:match.start(1)] + b'8001' + previous[match.end(1):]
        if standard == ACCOUNTS_UNIT:
            return int(match[1]), True
        if standard in (UNIT, PYTHON_UNIT) or hashlib.sha256(standard).hexdigest() in {
                item['files'][SERVICE] for item in legacy.values()}:
            return int(match[1]), False
    raise ValueError('Unrecognized service changes. Only a port override is supported. Kept the service intact.')


def account_settings(home):
    """Read the settings as systemd will, but accept only plain NAME=value lines."""
    for name in (SETTINGS, DEMO_GROUPS):
        path = home / name
        if not path.is_file():
            raise ValueError(f'Accounts need ~/{name}')
        if path.stat().st_mode & 0o077:
            raise ValueError(f'Other users can read ~/{name}. Run chmod 600 on it first.')
    settings = {}
    for line in (home / SETTINGS).read_text().splitlines():
        if not line.strip() or line.startswith('#'):
            continue
        match = re.fullmatch(r'(DEUXMOTS_[A-Z_]+)=([^\s"\'\\]+)', line)
        if not match:
            raise ValueError(f'Use only NAME=value lines without spaces or quotes in ~/{SETTINGS}')
        settings[match[1]] = match[2]
    return settings


def schema(database):
    # A stopped database in WAL mode cannot be opened read-only, because SQLite creates a helper file.
    connection = sqlite3.connect(f'{database.as_uri()}?mode=rw', uri=True)
    try:
        return connection.execute('PRAGMA user_version').fetchone()[0]
    finally:
        connection.close()


def check_guest_access(port):
    """Prove that the running server refuses a locked group."""
    client = build_opener(ProxyHandler({}))
    base = f'http://127.0.0.1:{port}'
    with client.open(base + '/api/v1/catalog', timeout=5) as response:
        catalog = json.load(response)
    locked = [g['id'] for g in catalog['groups'] + catalog['frenchGroups'] if g.get('access') == 'locked']
    if catalog.get('viewer') != 'guest' or not locked:
        raise RuntimeError('The new server does not limit guests')
    try:
        client.open(f'{base}/api/v1/groups/{locked[0]}/cards?release={catalog["release"]}', timeout=5).close()
    except HTTPError as error:
        if error.code == 403:
            return
        raise
    raise RuntimeError('The new server gave a guest a locked group')


def ready(release, port):
    client = build_opener(ProxyHandler({}))
    for _ in range(30):
        try:
            with client.open(f'http://127.0.0.1:{port}/api/v1/catalog', timeout=1) as response:
                if json.load(response)['release'] == release:
                    systemctl('is-active', '--quiet', SERVICE)
                    return
        except (OSError, ValueError, KeyError):
            pass
        time.sleep(0.3)
    raise RuntimeError(f'The new catalog did not become available on port {port}')


def checksum(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def inventory(folder):
    files = {}
    for item in folder.rglob('*'):
        if item.is_symlink() or not (item.is_file() or item.is_dir()):
            raise ValueError(f'Unexpected item in installation: {item}')
        if item.is_file() and item != folder / '.installed.json':
            files[str(item.relative_to(folder))] = checksum(item)
    return files


def collection(folder, key):
    return json.loads((folder / 'releases' / key / 'release.json').read_bytes())['collection']


def clean_legacy(home, legacy):
    for name, expected in legacy.items():
        folder = home / name
        if folder.is_dir() and not folder.is_symlink():
            if inventory(folder) == expected['files'] and not (folder / '.installed.json').exists():
                shutil.rmtree(folder)
            else:
                print(f'Kept modified directory {folder}')
        archive = home / (name + '.tar.gz')
        if archive.is_file() and not archive.is_symlink() and checksum(archive) == expected['archive']:
            archive.unlink()


def write_file(path, content):
    """Replace a file in one step, so that a full disk or a stop never leaves half of it."""
    if path.exists() and path.read_bytes() == content:
        return
    temporary = path.with_name(f'.{path.name}.new')
    try:
        with temporary.open('wb') as output:
            output.write(content)
            output.flush()
            os.fsync(output.fileno())  # Otherwise a power loss can leave an empty file under the new name.
        temporary.replace(path)
        folder = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(folder)
        finally:
            os.close(folder)
    finally:
        temporary.unlink(missing_ok=True)


def report(text):
    try:
        print(text, file=sys.stderr, flush=True)
    except OSError:
        pass  # The connection to the publishing computer is gone. Recovery matters more.


def attempt(step, *args, **options):
    """Run one recovery step. A failure is reported and does not prevent the next steps."""
    try:
        step(*args, **options)
        return True
    except (OSError, ValueError, subprocess.SubprocessError, sqlite3.Error) as error:
        report(f'Recovery step failed: {error}')
        return False


def return_data(servers, database, saved, before):
    """Undo a database upgrade that the previous program could not read."""
    try:
        if schema(database) == before:
            return
    except sqlite3.Error:
        pass
    for server in servers:
        try:
            result = subprocess.run([str(server), 'admin', '--db', str(database), 'restore', saved], check=False,
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        except OSError as error:
            report(error)
            continue
        report(result.stdout.strip())  # On success it names the copy of the replaced data.
        if result.returncode == 0:
            return
    report(f'The user data could not be returned. Restore {saved} by hand.')


def restore_timer(units, had_timer):
    if had_timer:
        for name, path in units.items():
            write_file(path, BACKUP_UNITS[name])
        systemctl('daemon-reload', check=False)
        systemctl('enable', '--now', BACKUP_TIMER, check=False)
    elif any(path.exists() for path in units.values()):
        systemctl('disable', '--now', BACKUP_TIMER, check=False)
        for path in units.values():
            path.unlink(missing_ok=True)


def roll_back(home, discard):
    """Return the installation described in the update record. It can be repeated after any stop."""
    record = home / RECORD
    state = json.loads(record.read_bytes())
    target, backup = home / 'deuxmots-api', home / PREVIOUS
    unit = home / '.config/systemd/user' / SERVICE
    previous = state['unit']
    # If this is interrupted too, the next update must not keep the version that failed.
    attempt(write_file, record, json.dumps({**state, 'failed': True}).encode())
    attempt(systemctl, 'stop', SERVICE, check=False)
    # The program and its service file come first. Everything after them may fail.
    if target.exists() and (backup.exists() or not state['installed']):
        target.rename(discard)
    if backup.exists():
        backup.rename(target)
    unit_returned = True
    if previous is None:
        attempt(systemctl, 'disable', SERVICE, check=False)
        unit.unlink(missing_ok=True)
    else:
        unit_returned = attempt(write_file, unit, previous.encode())
    if state['saved']:
        servers = [folder / 'deuxmots-server' for folder in (discard, target)]
        attempt(return_data, [s for s in servers if s.exists()], home / DATABASE, state['saved'], state['schema'])
    attempt(restore_timer, {name: unit.parent / name for name in BACKUP_UNITS}, state['timer'])
    attempt(systemctl, 'daemon-reload')
    if previous is not None and not attempt(systemctl, 'start', SERVICE):
        report(f'The previous version is back but did not start. Run: systemctl --user daemon-reload && systemctl --user start {SERVICE}')
    if unit_returned:
        record.unlink()
    else:
        report('The service file could not be returned. Free some disk space and run the same update again.')


@contextmanager
def undisturbed():
    """Finish a short critical step even if somebody asks this program to stop."""
    handlers = {name: signal.signal(name, signal.SIG_IGN) for name in STOP_SIGNALS}
    try:
        yield
    finally:
        for name, handler in handlers.items():
            signal.signal(name, handler)


def finish_update(home, discard):
    if (home / PREVIOUS).exists():
        (home / PREVIOUS).rename(discard)  # Deleted with the temporary folder.
    (home / RECORD).unlink()


def start_installed(home):
    if (home / '.config/systemd/user' / SERVICE).exists():
        attempt(systemctl, 'daemon-reload')
        attempt(systemctl, 'start', SERVICE)


def finish_interrupted_update(home):
    """Clean up after an update that was killed or lost power before it was complete."""
    for folder in home.glob(STAGE + '*'):  # The lock proves that no other update uses them.
        if folder.is_dir() and not folder.is_symlink():
            shutil.rmtree(folder)
    target, backup, record = home / 'deuxmots-api', home / PREVIOUS, home / RECORD
    if not record.exists():
        if os.path.lexists(backup):
            raise ValueError(f'Unexpected ~/{PREVIOUS}. Compare it with ~/deuxmots-api and move it away.')
        return
    try:
        state = json.loads(record.read_bytes())
    except ValueError:
        state = {}  # Complete, or damaged by a power loss.
    replaced = target.exists() and (backup.exists() or not state.get('installed', True))
    with tempfile.TemporaryDirectory(dir=home, prefix=STAGE) as tmp:
        if record.read_bytes() == COMPLETE:
            finish_update(home, Path(tmp) / 'previous')
        elif replaced and not state.get('failed'):
            # The new version may have run since a restart. Going back could turn accounts off or hide
            # what people saved, so keep it. The update that follows checks its own version.
            report('The last update was interrupted after it installed the new version. Keeping that version.')
            finish_update(home, Path(tmp) / 'previous')
            start_installed(home)
        elif state:
            report('The last update was interrupted. Returning the version before it.')
            roll_back(home, Path(tmp) / 'discard')
        else:
            report('The last update was interrupted before it changed the service. Starting the installed version.')
            if backup.exists():
                backup.rename(target)
            record.unlink()
            start_installed(home)


def install(home, package, requested_port=None, accounts=None):
    target = home / 'deuxmots-api'
    unit = home / '.config/systemd/user' / SERVICE
    unit.parent.mkdir(parents=True, exist_ok=True)
    legacy = json.loads(package.read('legacy.json'))
    if unit.is_symlink() or target.is_symlink():
        raise ValueError('Refusing to replace a symbolic link')
    finish_interrupted_update(home)
    previous = unit.read_bytes() if unit.exists() else None
    port, had_accounts = service_config(previous, legacy)
    accounts = had_accounts if accounts is None else accounts
    if requested_port is not None:
        if not 1 <= requested_port <= 65535:
            raise ValueError('Invalid HTTP port')
        port = requested_port
    new_unit = (ACCOUNTS_UNIT if accounts else UNIT).replace(b'--port 8001', f'--port {port}'.encode())
    settings = account_settings(home) if accounts else {}
    database = home / DATABASE
    units = {name: unit.parent / name for name in BACKUP_UNITS}
    for name, path in units.items():
        if path.is_symlink() or path.exists() and path.read_bytes() != BACKUP_UNITS[name]:
            raise ValueError(f'Unrecognized changes in {name}. Kept the service intact.')
    had_timer = units[BACKUP_TIMER].exists()
    if target.exists() and inventory(target) != json.loads((target / '.installed.json').read_bytes()):
        raise ValueError('Existing installation has local changes. Kept it intact.')
    with tempfile.TemporaryDirectory(dir=home, prefix=STAGE) as tmp:
        for entry in package.namelist():
            if entry.startswith('app/'):
                package.extract(entry, tmp)
        stage = Path(tmp) / 'app'
        release = (stage / 'releases/current').read_text().strip()
        server = stage / 'deuxmots-server'
        server.chmod(0o700)  # ZIP extraction drops the executable mode.
        # Prove that the exact program about to be installed runs here and accepts the release.
        command = [str(server), '--releases', str(stage / 'releases'), '--check']
        if accounts:
            command += ['--accounts-db', str(database), '--demo-groups', str(home / DEMO_GROUPS)]
        subprocess.run(command, check=True, env={**os.environ, **settings})
        files = inventory(stage)
        if target.exists():
            current = (target / 'releases/current').read_text().strip()
            if collection(target, current) != collection(stage, release):
                raise ValueError('Collection changes require separate installation')
        (stage / '.installed.json').write_text(json.dumps(files))
        backup, record = home / PREVIOUS, home / RECORD
        state = {'unit': None if previous is None else previous.decode(), 'installed': target.exists(), 'timer': had_timer,
                 'saved': None, 'schema': None}
        write_file(record, json.dumps(state).encode())
        try:
            if previous:
                systemctl('stop', SERVICE)
            if database.exists():
                # The database is unchanged since this copy if the update fails.
                output = subprocess.run([str(server), 'admin', '--db', str(database), 'backup', str(home / BACKUPS)],
                                        check=True, stdout=subprocess.PIPE, text=True).stdout
                state.update(saved=output.strip().removeprefix('Saved '), schema=schema(database))
                write_file(record, json.dumps(state).encode())
            if target.exists():
                target.rename(backup)
            stage.rename(target)
            write_file(unit, new_unit)
            systemctl('daemon-reload')
            systemctl('enable', '--now', SERVICE)
            ready(release, port)
            if accounts:
                check_guest_access(port)
                for name, path in units.items():
                    write_file(path, BACKUP_UNITS[name])
                systemctl('daemon-reload')
                systemctl('enable', '--now', BACKUP_TIMER)
            # Without accounts an existing timer stays, because it also deletes old personal data.
            with undisturbed():
                write_file(record, COMPLETE)
                finish_update(home, Path(tmp) / 'previous')
        except BaseException:
            with undisturbed():
                if record.exists() and record.read_bytes() != COMPLETE:
                    roll_back(home, Path(tmp) / 'discard')
            raise
        clean_legacy(home, legacy)
        print(f'DeuxMots {release[:8]} ready on HTTP port {port}' + (' with accounts, for the HTTPS proxy only' if accounts else ''))


def stopped(number, _):
    raise RuntimeError(f'stopped by {signal.Signals(number).name}')


if __name__ == '__main__':
    os.umask(0o077)
    for name in STOP_SIGNALS:
        signal.signal(name, stopped)
    home = Path.home()
    parser = argparse.ArgumentParser()
    parser.add_argument('--port', type=int)
    parser.add_argument('--accounts', choices=('on', 'off'))
    options = parser.parse_args()
    with (home / '.deuxmots-update.lock').open('a') as lock, ZipFile(sys.argv[0]) as package:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            install(home, package, options.port, None if options.accounts is None else options.accounts == 'on')
        except (ValueError, RuntimeError, OSError, subprocess.CalledProcessError, sqlite3.Error) as error:
            sys.exit(f'DeuxMots update failed: {error}')
