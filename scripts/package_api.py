#!/usr/bin/env python3
"""Package a single published DeuxMots release for a Linux user service."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import tarfile
import tempfile
from zipfile import BadZipFile, ZIP_DEFLATED, ZipFile

from dictionary import ROOT, digest, verify_release


def legacy_packages(folder, collection):
    # Identify exact previous installs locally. Never remove a directory based on name alone.
    known = {}
    for archive in folder.glob('deuxmots-api-????????.tar.gz'):
        name = archive.name.removesuffix('.tar.gz')
        if not re.fullmatch('deuxmots-api-[0-9a-f]{8}', name):
            continue
        with tarfile.open(archive) as package:
            release = package.extractfile(f'{name}/releases/current').read().decode().strip()
            if not release.startswith(name[-8:]):
                continue
            meta = json.load(package.extractfile(f'{name}/releases/{release}/release.json'))
            if meta['collection'] != collection:
                continue
            files = {item.name[len(name)+1:]: digest(package.extractfile(item).read())
                     for item in package if item.isfile() and item.name.startswith(name + '/')}
            known[name] = {'archive': digest(archive.read_bytes()), 'files': files}
    return known


def build_server(output):
    """Compile the server for 64-bit Intel or AMD Linux. It needs no libraries on the target."""
    target = dict(GOOS='linux', GOARCH='amd64', CGO_ENABLED='0')
    subprocess.run(['go', 'build', '-trimpath', '-o', str(output), '.'], cwd=ROOT / 'server',
                   env={**os.environ, **target}, check=True)


def build(releases, collection, output, server):
    release = (releases / 'current').read_text().strip()
    if not re.fullmatch('[0-9a-f]{64}', release):
        raise ValueError('Invalid release ID')
    source = releases / release
    if verify_release(source)['collection'] != collection:
        raise ValueError('Collection differs from selected release')
    manifest = json.loads((source / 'manifest.json').read_bytes())
    for unused in ('static.tar', 'static/src/dictionaries.generated.js', 'static/server.py',
                   'static/run.sh', 'static/release-media.json'):
        manifest.pop(unused, None)
    previous = legacy_packages(releases.parent, collection)
    with tempfile.NamedTemporaryFile(dir=output.parent, delete=False) as temp:
        staging = Path(temp.name)
    try:
        with ZipFile(staging, 'w', compression=ZIP_DEFLATED) as package:
            package.write(ROOT / 'scripts/install_api.py', '__main__.py')
            package.writestr('legacy.json', json.dumps(previous))
            package.write(server, 'app/deuxmots-server')
            package.writestr('app/releases/current', release)
            prefix = f'app/releases/{release}/'
            package.writestr(prefix + 'manifest.json', json.dumps(manifest))
            for path in manifest:
                package.write(source / path, prefix + path)
        os.replace(staging, output)
    finally:
        staging.unlink(missing_ok=True)


def verify_bundle(stream, releases, collection):
    release = (releases / 'current').read_text().strip()
    if not re.fullmatch('[0-9a-f]{64}', release):
        raise ValueError('Invalid release ID')
    with ZipFile(stream) as package:
        if package.read('app/releases/current').decode() != release:
            raise ValueError('Package is stale')
        raw = package.read(f'app/releases/{release}/release.json')
        if json.loads(raw)['collection'] != collection or raw != (releases / release / 'release.json').read_bytes():
            raise ValueError('Package does not match the selected collection and release')
        if package.testzip() is not None:
            raise ValueError('Package checksum failed')
    stream.seek(0)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--collection', default='samples')
    parser.add_argument('--releases', type=Path, default=ROOT / 'data/local/releases')
    parser.add_argument('--target', help='SSH destination for immediate installation')
    parser.add_argument('--deploy-built', action='store_true', help='Send the previously built package unchanged')
    parser.add_argument('--port', type=int, help='Explicit HTTP service port on deployment')
    parser.add_argument('--accounts', choices=('on', 'off'), help='Turn accounts on or off on deployment. Kept as they are by default')
    args = parser.parse_args()
    if args.accounts and not args.target:
        parser.error('--accounts requires --target')
    if args.port is not None and (not args.target or not 1 <= args.port <= 65535):
        parser.error('--port requires --target and a port between 1 and 65535')
    if args.deploy_built and not args.target:
        parser.error('--deploy-built requires --target user@server')
    output = args.releases.resolve().parent / 'deuxmots-api.pyz'
    if not args.deploy_built:
        try:
            with tempfile.TemporaryDirectory() as folder:
                server = Path(folder) / 'deuxmots-server'
                build_server(server)
                build(args.releases, args.collection, output, server)
        except FileNotFoundError as error:
            parser.error(f'{error}. Building requires Go and a published release.')
        except subprocess.CalledProcessError as error:
            parser.exit(error.returncode, 'The Go server did not compile. No package was built.\n')
        print(f'Built {output}', flush=True)
    if args.target:
        remote = """set -eu
umask 077
update=$(mktemp)
trap 'rm -f "$update"' EXIT
cat > "$update"
/usr/bin/python3 -B "$update"
"""
        if args.port is not None:
            remote = remote.rstrip() + f' --port {args.port}\n'
        if args.accounts:
            remote = remote.rstrip() + f' --accounts {args.accounts}\n'
        try:
            with output.open('rb') as stream:
                verify_bundle(stream, args.releases, args.collection)
                subprocess.run(['ssh', '-T', '--', args.target, remote], stdin=stream, check=True)
        except subprocess.CalledProcessError as error:
            parser.exit(error.returncode, 'Deployment failed. See SSH or installer message above.\n')
        except (FileNotFoundError, ValueError, BadZipFile, KeyError) as error:
            parser.error(f'{error}. Check the package and SSH installation before deploying.')


if __name__ == '__main__':
    main()
