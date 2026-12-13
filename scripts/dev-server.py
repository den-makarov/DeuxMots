#!/usr/bin/env python3
"""Manage the local development server without stopping unrelated processes."""
import argparse
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / 'dist' / 'dev-server.pid'
LOG = ROOT / 'dist' / 'dev-server.log'
MARKER = str(Path(__file__).resolve())


def running_pid():
    try:
        pid = int(STATE.read_text().strip())
        if pid <= 1:
            return None
        result = subprocess.run(['ps', '-p', str(pid), '-o', 'command='], capture_output=True, text=True, check=False)
        if result.stderr.strip():
            raise RuntimeError(f'Cannot inspect the saved server PID: {result.stderr.strip()}')
        command = result.stdout
        return pid if MARKER in command and ' serve ' in f' {command} ' else None
    except (OSError, ValueError):
        return None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=['start', 'stop', 'serve'])
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--port', type=int, default=8000)
    args = parser.parse_args()
    if args.action == 'serve':
        from functools import partial
        from http.server import ThreadingHTTPServer
        from server import AppHandler
        ThreadingHTTPServer((args.host, args.port), partial(AppHandler, directory=str(ROOT))).serve_forever()
    elif args.action == 'start':
        if running_pid():
            print('Development server is already running.')
            return
        STATE.parent.mkdir(exist_ok=True)
        with LOG.open('a') as log:
            process = subprocess.Popen([sys.executable, MARKER, 'serve', '--host', args.host, '--port', str(args.port)], stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, start_new_session=True)
        time.sleep(0.3)
        if process.poll() is not None:
            sys.exit(f'Could not start server; see {LOG}.')
        STATE.write_text(str(process.pid))
        print(f'Server running at http://{args.host}:{args.port} (PID {process.pid}); log: {LOG}')
    else:
        pid = running_pid()
        if pid:
            os.kill(pid, signal.SIGTERM)
            print(f'Stopped development server (PID {pid}).')
        else:
            print('No managed development server is running.')
        STATE.unlink(missing_ok=True)


if __name__ == '__main__':
    try:
        main()
    except RuntimeError as error:
        sys.exit(str(error))
