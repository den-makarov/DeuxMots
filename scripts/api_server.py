#!/usr/bin/env python3
"""Opt-in read-only release API; no database or WiktApi calls on learner requests."""
import argparse
import io
import json
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path
import re
from urllib.parse import parse_qs, unquote, urlsplit

from dictionary import digest, verify_release
from server import AppHandler


class ReleaseHandler(AppHandler):
    def __init__(self, *args, releases, **kwargs):
        self.releases = releases
        super().__init__(*args, **kwargs)

    def load_release(self, release):
        # Releases are immutable. Verify once on first use per process, including historic releases.
        if not (self.releases / release).is_dir():
            raise FileNotFoundError('Release expired')
        if not hasattr(self.server, 'release_cache'):
            self.server.release_cache = {}
        if release not in self.server.release_cache:
            self.server.release_cache[release] = verify_release(self.releases / release, api_only=True)
        return self.server.release_cache[release]

    def json_response(self, status, body):
        raw = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(raw)))
        self.end_headers()
        return io.BytesIO(raw)

    def failure(self, status, code, message):
        return self.json_response(status, {'error': {'code': code, 'message': message}})

    def send_head(self):
        url = urlsplit(self.path)
        path = unquote(url.path)
        if path == '/healthz':
            return self.json_response(200, {'ready': True})
        if path in ('/', '/index.html'):
            raw = (Path(self.directory) / 'index.html').read_bytes().replace(b'<html lang="en">', b'<html lang="en" data-source="api">')
            self.send_response(200)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.send_header('Content-Length', str(len(raw)))
            self.end_headers()
            return io.BytesIO(raw)
        if not path.startswith('/api/') and not path.startswith('/media/'):
            return super().send_head()
        try:
            current = (self.releases / 'current').read_text().strip()
            if not re.fullmatch('[0-9a-f]{64}', current):
                raise ValueError('Invalid pointer')
            active = self.load_release(current)
        except (OSError, ValueError):
            return self.failure(503, 'release_unavailable', 'No valid published release')
        if path == '/api/v1/catalog':
            return self.json_response(200, {k: active[k] for k in ('schemaVersion', 'collection', 'release')} | {
                k: active['data'][k] for k in ('groups', 'frenchGroups', 'coverage', 'curriculum') if k in active['data']})
        media = re.fullmatch(r'/media/([0-9a-f]{64}\.(?:ogg|mp3))', path)
        if not (media or re.fullmatch('/api/v1/groups/[^/]+/cards', path)
                or re.fullmatch('/api/v1/cards/[^/]+/details', path)):
            return self.failure(404, 'not_found', 'Unknown resource')
        params = parse_qs(url.query)
        requested = params.get('release', [])
        if len(requested) != 1 or not re.fullmatch('[0-9a-f]{64}', requested[0]):
            return self.failure(400, 'invalid_release', 'One valid release parameter is required')
        release = requested[0]
        try:
            selected = self.load_release(release)
        except FileNotFoundError:
            return self.failure(410, 'release_expired', 'Release unavailable; reload to select the current release')
        except (OSError, ValueError):
            return self.failure(503, 'release_unavailable', 'Release failed verification')
        if selected['collection'] != active['collection']:
            return self.failure(410, 'release_expired', 'Release unavailable for this collection')
        envelope = {k: selected[k] for k in ('schemaVersion', 'collection', 'release')}
        data = selected['data']
        match = re.fullmatch('/api/v1/groups/([^/]+)/cards', path)
        if match:
            group = match[1]
            if group not in {g['id'] for g in data['groups'] + data['frenchGroups']}:
                return self.failure(404, 'not_found', 'Unknown group')
            return self.json_response(200, envelope | {'groupId': group, 'cards': [c for c in data['english'] + data['french'] if c['groupId'] == group]})
        match = re.fullmatch('/api/v1/cards/([^/]+)/details', path)
        if match:
            card = next((c for c in data['english'] + data['french'] if c['id'] == match[1]), None)
            if card:
                return self.json_response(200, envelope | {'cardId': card['id'], 'details': card.get('details', [])})
        if media:
            asset = self.releases / release / 'static/media' / media[1]
            if asset.is_file() and any(c.get('audio', {}).get('path') == 'media/' + media[1] for c in data['english'] + data['french']):
                raw = asset.read_bytes()
                if digest(raw) != asset.stem:
                    return self.failure(503, 'media_unavailable', 'Audio failed verification')
                self.send_response(200)
                self.send_header('Content-Type', 'audio/ogg' if asset.suffix == '.ogg' else 'audio/mpeg')
                self.send_header('Content-Length', str(len(raw)))
                self.end_headers()
                return io.BytesIO(raw)
        return self.failure(404, 'not_found', 'Unknown resource')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--releases', type=Path, default=Path('data/local/releases'))
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--port', type=int, default=8001)
    args = parser.parse_args()
    release = (args.releases / 'current').read_text().strip()
    verify_release(args.releases / release, api_only=True)
    root = args.releases / release / 'static'
    handler = partial(ReleaseHandler, directory=str(root.resolve()), releases=args.releases.resolve())
    with ThreadingHTTPServer((args.host, args.port), handler) as server:
        print(f'DeuxMots API on {args.host}:{server.server_port}', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == '__main__':
    main()
