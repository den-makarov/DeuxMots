#!/usr/bin/env python3
"""Prepare a pinned Dockerfile from a clean exact upstream checkout; no downloads."""
import argparse
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--checkout', type=Path, required=True)
    parser.add_argument('--output', type=Path, default=ROOT / 'data/local/WiktApi.Dockerfile')
    args = parser.parse_args()
    lock = json.loads((ROOT / 'config/wiktapi.lock.json').read_text())
    revision = subprocess.check_output(['git', '-C', str(args.checkout), 'rev-parse', 'HEAD'], text=True).strip()
    dirty = subprocess.check_output(['git', '-C', str(args.checkout), 'status', '--porcelain'], text=True).strip()
    if revision != lock['revision'] or dirty:
        parser.error('An exact clean checkout of the locked revision is required')
    if args.output.resolve().is_relative_to(args.checkout.resolve()):
        parser.error('Write generated Dockerfile outside the upstream checkout')
    source = (args.checkout / 'Dockerfile').read_text()
    patches = {
        'FROM node:22 AS deps': 'FROM ' + lock['observedBuildBase'] + ' AS deps',
        'FROM node:22 AS worker': 'FROM ' + lock['observedBuildBase'] + ' AS worker',
        'FROM node:22-slim\n': 'FROM ' + lock['runtimeBase'] + ' AS runtime\n',
        'RUN pnpm pkg delete scripts.prepare && pnpm run build:api': 'RUN pnpm --dir packages/api exec nitro build',
    }
    for old, new in patches.items():
        if source.count(old) != 1:
            parser.error('Pinned Dockerfile shape changed; review adapter')
        source = source.replace(old, new)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(source)
    print(args.output)


if __name__ == '__main__':
    main()
