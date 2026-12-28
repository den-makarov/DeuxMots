"""Linux entry point for the self-contained DeuxMots API updater."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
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


def systemctl(*args, check=True):
    subprocess.run(['systemctl', '--user', *args], check=check)


def service_config(previous, legacy):
    """Allow only a port override on a known service, including versioned installs."""
    if previous is None:
        return UNIT, 8001
    match = re.search(rb' --port ([1-9][0-9]{0,4})\n', previous)
    if match and int(match[1]) <= 65535:
        standard = previous[:match.start(1)] + b'8001' + previous[match.end(1):]
        if standard in (UNIT, PYTHON_UNIT) or hashlib.sha256(standard).hexdigest() in {
                item['files'][SERVICE] for item in legacy.values()}:
            return UNIT.replace(b'--port 8001', b'--port ' + match[1]), int(match[1])
    raise ValueError('Unrecognized service changes. Only a port override is supported. Kept the service intact.')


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


def install(home, package, requested_port=None):
    target = home / 'deuxmots-api'
    unit = home / '.config/systemd/user' / SERVICE
    unit.parent.mkdir(parents=True, exist_ok=True)
    legacy = json.loads(package.read('legacy.json'))
    if unit.is_symlink() or target.is_symlink():
        raise ValueError('Refusing to replace a symbolic link')
    previous = unit.read_bytes() if unit.exists() else None
    new_unit, port = service_config(previous, legacy)
    if requested_port is not None:
        if not 1 <= requested_port <= 65535:
            raise ValueError('Invalid HTTP port')
        port = requested_port
        new_unit = UNIT.replace(b'--port 8001', f'--port {port}'.encode())
    if target.exists() and inventory(target) != json.loads((target / '.installed.json').read_bytes()):
        raise ValueError('Existing installation has local changes. Kept it intact.')
    with tempfile.TemporaryDirectory(dir=home, prefix='.deuxmots-stage-') as tmp:
        for entry in package.namelist():
            if entry.startswith('app/'):
                package.extract(entry, tmp)
        stage = Path(tmp) / 'app'
        release = (stage / 'releases/current').read_text().strip()
        server = stage / 'deuxmots-server'
        server.chmod(0o700)  # ZIP extraction drops the executable mode.
        # Prove that the exact program about to be installed runs here and accepts the release.
        subprocess.run([str(server), '--releases', str(stage / 'releases'), '--check'], check=True)
        files = inventory(stage)
        if target.exists():
            current = (target / 'releases/current').read_text().strip()
            if collection(target, current) != collection(stage, release):
                raise ValueError('Collection changes require separate installation')
        (stage / '.installed.json').write_text(json.dumps(files))
        backup = home / '.deuxmots-previous'
        if backup.exists() or backup.is_symlink():
            raise ValueError('Previous recovery directory still exists')
        if previous:
            systemctl('stop', SERVICE)
        try:
            if target.exists():
                target.rename(backup)
            stage.rename(target)
            unit.write_bytes(new_unit)
            systemctl('daemon-reload')
            systemctl('enable', '--now', SERVICE)
            ready(release, port)
        except BaseException:
            if not stage.exists():
                systemctl('stop', SERVICE, check=False)
                target.rename(stage)
            if backup.exists():
                backup.rename(target)
            if previous:
                unit.write_bytes(previous)
                systemctl('daemon-reload')
                systemctl('start', SERVICE)
            else:
                systemctl('disable', SERVICE, check=False)
                unit.unlink(missing_ok=True)
                systemctl('daemon-reload')
            raise
        if backup.exists():
            shutil.rmtree(backup)
        clean_legacy(home, legacy)
        print(f'DeuxMots {release[:8]} ready on HTTP port {port}')


if __name__ == '__main__':
    os.umask(0o077)
    home = Path.home()
    with (home / '.deuxmots-update.lock').open('a') as lock, ZipFile(sys.argv[0]) as package:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            install(home, package, int(sys.argv[1]) if len(sys.argv) > 1 else None)
        except (ValueError, RuntimeError, OSError, subprocess.CalledProcessError) as error:
            sys.exit(f'DeuxMots update failed: {error}')
