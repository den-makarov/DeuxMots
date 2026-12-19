#!/usr/bin/env python3
"""Serve the application assets for a local-network test deployment."""
import argparse
import json
import re
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

ASSETS = {
    '/', '/index.html', '/style.css', '/favicon.ico', '/apple-touch-icon.png',
    '/src/provider.js', '/src/main.js', '/src/app.js', '/src/deck.js', '/src/dictionaries.generated.js',
    '/THIRD_PARTY_NOTICES.md', '/about.html', '/LICENSE',
}


class AppHandler(SimpleHTTPRequestHandler):
    # Show the attribution notice in the browser rather than downloading it.
    extensions_map = {**SimpleHTTPRequestHandler.extensions_map, '.md': 'text/plain; charset=utf-8'}

    def guess_type(self, path):
        if Path(path).name == 'LICENSE':
            return 'text/plain; charset=utf-8'
        return super().guess_type(path)

    def handle_one_request(self):
        # A TLS handshake starts with record type 0x16, never an HTTP method.
        # Detect it before readline() waits for a newline or logs binary bytes.
        try:
            first = self.rfile.peek(1)
        except (ConnectionResetError, TimeoutError):
            self.close_connection = True
            return
        if first.startswith(b'\x16'):
            self.close_connection = True
            if not getattr(self.server, 'reported_tls', False):
                self.server.reported_tls = True
                self.log_message('HTTPS probe on HTTP port %s. Use http:// or a TLS proxy.', self.server.server_port)
            return
        super().handle_one_request()

    def send_head(self):
        # A development checkout also contains Git metadata, CSVs, and scripts.
        # Serve only the files used by the browser, without directory listings.
        path = unquote(urlsplit(self.path).path)
        if path == '/apple-touch-icon-precomposed.png':
            self.path = path = '/apple-touch-icon.png'
        media = False
        if re.fullmatch(r'/media/[0-9a-f]{64}\.(ogg|mp3)', path):
            try:
                media = path.removeprefix('/media/') in json.loads((Path(self.directory) / 'release-media.json').read_text())
            except (OSError, ValueError):
                pass
        if path not in ASSETS and not media:
            self.send_error(404, 'File not found')
            return None
        # Ignore validators from browsers that cached an earlier server version.
        if 'If-Modified-Since' in self.headers:
            del self.headers['If-Modified-Since']
        return super().send_head()

    def list_directory(self, path):
        self.send_error(404, 'File not found')
        return None

    def end_headers(self):
        # Test deployments are updated frequently; reload must fetch the new files.
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        super().end_headers()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--host', default='0.0.0.0')
    parser.add_argument('--port', type=int, default=8000)
    parser.add_argument('--directory', type=Path, default=Path.cwd())
    args = parser.parse_args()
    root = args.directory.resolve()
    for asset in ASSETS - {'/'}:
        if not (root / asset.lstrip('/')).is_file():
            parser.error(f'Missing application asset: {asset}. Run make build or re-extract the package.')
    handler = partial(AppHandler, directory=str(root))
    with ThreadingHTTPServer((args.host, args.port), handler) as server:
        print(f'Serving DeuxMots on {args.host}:{server.server_port}', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == '__main__':
    main()
