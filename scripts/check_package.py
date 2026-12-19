#!/usr/bin/env python3
"""Smoke-test an extracted release without installing a service."""
import argparse
import json
import os
from pathlib import Path
import socket
import subprocess
import tarfile
import tempfile
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


def check(archive):
    with tempfile.TemporaryDirectory(prefix='deuxmots-check-') as temporary:
        with tarfile.open(archive) as package:
            for item in package.getmembers():
                path = Path(item.name)
                if (path.parts[0] != 'deuxmots' or '..' in path.parts or path.is_absolute()
                        or item.issym() or item.islnk()):
                    raise ValueError(f'Unexpected archive member: {item.name}')
                if item.pax_headers or path.name.startswith('._'):
                    raise ValueError(f'Unexpected archive metadata: {item.name}')
            package.extractall(temporary)
        root = Path(temporary) / 'deuxmots'
        for name in ('run.sh', 'install.sh'):
            assert os.access(root / name, os.X_OK), f'{name} is not executable'
            subprocess.run(['/bin/sh', '-n', str(root / name)], check=True)
        module = (root / 'src/dictionaries.generated.js').read_text(encoding='utf-8')
        data = json.loads(module.split('export const dictionaries = ', 1)[1].removesuffix(';\n'))
        assert data['english'] and data['french'], 'Release has an empty dictionary'
        for language, metadata in (('english', 'groups'), ('french', 'frenchGroups')):
            groups = {group['id']: group for group in data[metadata]}
            assert all(card['groupId'] in groups for card in data[language]), 'Invalid group reference'
            for group_id, group in groups.items():
                assert sum(card['groupId'] == group_id for card in data[language]) == group['available']
        assert not (root / '.git').exists() and not (root / 'data').exists()
        assert 'Creative Commons Attribution-ShareAlike' in (root / 'THIRD_PARTY_NOTICES.md').read_text(encoding='utf-8'), 'Missing attribution notice'
        assert 'THIRD_PARTY_NOTICES.md' in (root / 'install.sh').read_text(encoding='utf-8'), 'Installer omits attribution notice'
        with socket.socket() as reservation:
            reservation.bind(('127.0.0.1', 0))
            port = reservation.getsockname()[1]
        environment = {**os.environ, 'HOST': '127.0.0.1', 'PORT': str(port)}
        with (Path(temporary) / 'server.log').open('w+') as log:
            server = subprocess.Popen(['/bin/sh', str(root / 'run.sh')], env=environment,
                                      stdin=subprocess.DEVNULL, stdout=log, stderr=log)
            base = f'http://127.0.0.1:{port}'
            try:
                for attempt in range(50):
                    try:
                        with urlopen(base, timeout=1) as response:
                            assert b'LEARNING LANGUAGE' in response.read()
                        break
                    except URLError:
                        if server.poll() is not None:
                            log.seek(0)
                            raise RuntimeError(log.read())
                        time.sleep(0.1)
                else:
                    raise RuntimeError('Packaged server did not start')
                for asset in ('/', '/about.html', '/LICENSE', '/style.css', '/favicon.ico', '/apple-touch-icon.png', '/apple-touch-icon-precomposed.png', '/src/main.js', '/src/app.js',
                              '/src/deck.js', '/src/provider.js', '/src/dictionaries.generated.js', '/THIRD_PARTY_NOTICES.md'):
                    for method in ('GET', 'HEAD'):
                        with urlopen(Request(base + asset, method=method), timeout=2) as response:
                            assert response.status == 200, asset
                            assert response.headers['Cache-Control'] == 'no-store', asset
                            if asset == '/about.html' and method == 'GET':
                                page = response.read()
                                assert b'Version <code>' in page and b'{{version}}' not in page
                                assert b'github.com/den-makarov/DeuxMots' in page
                            if asset == '/LICENSE' and method == 'GET':
                                assert response.headers['Content-Type'].startswith('text/plain')
                                assert b'MIT License' in response.read()
                            if asset.endswith('.png'):
                                assert response.headers['Content-Type'] == 'image/png'
                                if method == 'GET':
                                    assert response.read().startswith(b'\x89PNG\r\n\x1a\n')
                            if asset.endswith('.js'):
                                assert 'javascript' in response.headers['Content-Type'], asset
                            if asset.endswith('.md'):
                                assert response.headers['Content-Type'].startswith('text/plain'), asset
                with urlopen(Request(base + '/style.css', headers={'If-Modified-Since': 'Wed, 01 Jan 2098 00:00:00 GMT'}), timeout=2) as response:
                    assert response.status == 200, 'Old browser cache must not conceal an update'
                for asset in ('/.git/config', '/README.md', '/install.sh', '/server.py',
                              '/src/', '/data/private/english-terms.csv', '/data/samples/english-terms.csv', '/%2e%2e/README.md'):
                    try:
                        urlopen(base + asset, timeout=2).close()
                    except HTTPError as error:
                        assert error.code == 404, asset
                    else:
                        raise AssertionError(f'Non-application asset exposed: {asset}')
                index = root / 'index.html'
                backup = root / 'index.html.hold'
                index.rename(backup)
                try:
                    try:
                        urlopen(base + '/', timeout=2).close()
                    except HTTPError as error:
                        assert error.code == 404
                    else:
                        raise AssertionError('Missing index must not reveal a directory listing')
                finally:
                    backup.rename(index)
                count = len(data['english']) + len(data['french'])
                print(f'Package check passed: {count} cards, all assets served, no directory exposure or stale caching.')
            finally:
                server.terminate()
                try:
                    server.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    server.kill()
                    server.wait(timeout=5)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path)
    args = parser.parse_args()
    check(args.archive)


if __name__ == '__main__':
    main()
