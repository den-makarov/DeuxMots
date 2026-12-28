#!/usr/bin/env python3
"""Compare the Go server with the Python API server for every resource of a release."""
import argparse
from http.client import HTTPConnection
import json
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time

import dictionary as d
from server import ASSETS


def free_port():
    with socket.socket() as probe:
        probe.bind(('127.0.0.1', 0))
        return probe.getsockname()[1]


# The whole collection in one file. Go never serves it, because guests may see only a few groups.
BUNDLE = '/src/dictionaries.generated.js'


# Python takes these names from the operating system, so they vary between computers.
SAME_TYPE = {'application/javascript': 'text/javascript', 'image/vnd.microsoft.icon': 'image/x-icon'}


class Client:
    def __init__(self, command, releases):
        self.port = free_port()
        self.process = subprocess.Popen([*command, '--releases', str(releases), '--host', '127.0.0.1',
                                         '--port', str(self.port)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(100):
            try:
                self.fetch('GET', '/healthz')
                return
            except OSError:
                time.sleep(0.1)
        self.close()
        raise ValueError('Server did not start: ' + command[0])

    def fetch(self, method, path):
        connection = HTTPConnection('127.0.0.1', self.port, timeout=10)
        try:
            connection.request(method, path)
            response = connection.getresponse()
            raw = response.read()
        finally:
            connection.close()
        kind = response.headers.get('Content-Type', '')
        if kind.startswith('application/json'):
            body = json.loads(raw) if raw else None
        else:
            body = raw if response.status == 200 else None  # Plain error pages may differ.
        names = ('Cache-Control', 'X-Content-Type-Options')
        # Text types may name their encoding. That does not change the content.
        media = kind.split(';')[0] if response.status == 200 else ''
        media = SAME_TYPE.get(media, media)
        return response.status, media, [response.headers.get(n) for n in names], body

    def close(self):
        self.process.terminate()
        self.process.wait(10)


def paths(release, data):
    pin = '?release=' + release
    yield from sorted(ASSETS - {BUNDLE})
    yield from ('/healthz', '/api/v1/catalog', '/api/v1/other', '/release.json', '/release-media.json', '/static',
                '/apple-touch-icon-precomposed.png', '/api/v1/groups/none/cards' + pin, '/api/v1/cards/none/details' + pin)
    groups = [g['id'] for g in data['groups'] + data['frenchGroups']]
    cards = data['english'] + data['french']
    yield from (f'/api/v1/groups/{key}/cards{pin}' for key in groups)
    # Every card with details, plus an even sample of the rest.
    yield from (f'/api/v1/cards/{c["id"]}/details{pin}' for n, c in enumerate(cards) if c.get('details') or n % 50 == 0)
    yield from (f'/{c["audio"]["path"]}{pin}' for c in cards if 'audio' in c)
    for query in ('', '?release=bad', '?release=' + '0' * 64, pin + '&release=' + release):
        yield f'/api/v1/groups/{groups[0]}/cards{query}'


def compare(binary, releases):
    release = (releases / 'current').read_text().strip()
    data = d.verify_release(releases / release, api_only=True)['data']
    servers = []
    try:
        servers.append(Client([sys.executable, str(d.ROOT / 'scripts/api_server.py')], releases))
        servers.append(Client([str(binary)], releases))
        if servers[1].fetch('GET', BUNDLE)[0] != 404:
            raise ValueError('The Go server exposes the complete dictionary')
        count = 0
        for path in paths(release, data):
            for method in ('GET', 'HEAD') if count < 40 else ('GET',):
                old, new = (server.fetch(method, path) for server in servers)
                if old != new:
                    raise ValueError(f'{method} {path.split("?")[0]} differs: {old[:3]} and {new[:3]}')
                count += 1
        return count
    finally:
        for server in servers:
            server.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('binary', type=Path)
    parser.add_argument('--releases', type=Path, help='Release directory. Defaults to a temporary sample release')
    args = parser.parse_args()
    try:
        if args.releases:
            count = compare(args.binary.resolve(), args.releases)
        else:
            with tempfile.TemporaryDirectory() as folder:
                releases = Path(folder)
                payload = d.inventory(d.ROOT / 'data/samples')[1]
                raw = b'OggS synthetic parity recording'
                name = d.digest(raw) + '.ogg'
                payload['english'][0].update(audio=dict(path='media/' + name, dialect='test'), details=[dict(text='Note')])
                d.write_release(releases, 'samples', 'parity', payload, [], {name: raw}, 'Notices', {})
                count = compare(args.binary.resolve(), releases)
    except (OSError, ValueError) as error:
        parser.exit(1, f'Server comparison failed: {error}\n')
    print(f'Go and Python servers match on {count} requests')


if __name__ == '__main__':
    main()
