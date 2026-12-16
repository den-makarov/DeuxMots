#!/usr/bin/env python3
"""Resume pinned Kaikki source downloads with bounded HTTP range concurrency."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import shutil
import time
from urllib.request import Request, urlopen

from stage_lexicon import SOURCES


def fetch_block(job):
    edition, start, end, path = job
    spec = SOURCES[edition]
    length = end - start + 1
    for attempt in range(5):
        have = path.stat().st_size if path.exists() else 0
        if have == length:
            return
        if have > length:
            raise ValueError('Invalid saved range length')
        try:
            request = Request(spec['url'], headers={'Range': f'bytes={start + have}-{end}', 'If-Match': spec['etag']})
            with urlopen(request, timeout=45) as response:
                if response.status != 206 or response.headers.get('Content-Range') != f'bytes {start + have}-{end}/{spec["bytes"]}':
                    raise ValueError('Server did not return the requested pinned range')
                with path.open('ab') as output:
                    while True:
                        chunk = response.read(256 * 1024)
                        if not chunk:
                            break
                        output.write(chunk)
            if path.stat().st_size == length:
                return
        except OSError:
            if attempt == 4:
                raise
            time.sleep(min(2 ** attempt, 10))
    raise RuntimeError('Incomplete range after retries')


def download(root, workers):
    root.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(root).free < 20 * 1024 ** 3:
        raise RuntimeError('At least 20 GiB of disk reserve required')
    jobs, parts = [], {}
    for edition, spec in SOURCES.items():
        final = root / (edition + '.jsonl.gz')
        if final.exists():
            if final.stat().st_size != spec['bytes']:
                raise ValueError('Existing source has wrong size')
            continue
        prefix = root / (edition + '.prefix')
        previous = root / (edition + '.jsonl.gz.part')
        if previous.exists() and not prefix.exists():
            previous.rename(prefix)
        offset = prefix.stat().st_size if prefix.exists() else 0
        parts[edition] = [prefix] if offset else []
        for start in range(offset, spec['bytes'], 32 * 1024 ** 2):
            end = min(start + 32 * 1024 ** 2, spec['bytes']) - 1
            path = root / f'{edition}.{start}-{end}.range'
            jobs.append((edition, start, end, path))
            parts[edition].append(path)
    # Interleave editions so both downloads progress.
    jobs.sort(key=lambda job: job[1])
    with ThreadPoolExecutor(max_workers=workers) as executor:
        futures = [executor.submit(fetch_block, job) for job in jobs]
        while not all(f.done() for f in futures):
            for future in futures:
                if future.done():
                    future.result()
            print(json.dumps({lang: {'downloadedBytes': sum(p.stat().st_size for p in paths if p.exists()), 'totalBytes': SOURCES[lang]['bytes']} for lang, paths in parts.items()}), flush=True)
            time.sleep(30)
        for future in futures:
            future.result()
    for edition, paths in parts.items():
        staging = root / (edition + '.assembled')
        with staging.open('wb') as output:
            for path in paths:
                with path.open('rb') as source:
                    shutil.copyfileobj(source, output, 1024 * 1024)
        if staging.stat().st_size != SOURCES[edition]['bytes']:
            raise ValueError('Assembled source has wrong size')
        staging.rename(root / (edition + '.jsonl.gz'))
        # Retain ranges until gzip/JSON integrity validation has passed downstream.
    print('Both pinned source files downloaded. Run stage_lexicon.py for gzip/JSON integrity and SHA-256.', flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path('data/local/lexicon/downloads'))
    parser.add_argument('--workers', type=int, choices=range(1, 9), default=8)
    args = parser.parse_args()
    download(args.root, args.workers)
