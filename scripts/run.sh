#!/bin/sh
# Run in the foreground; HOST and PORT can be overridden in the environment.
set -eu
cd "$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
exec python3 -u ./server.py --port "${PORT:-8000}" --host "${HOST:-0.0.0.0}" --directory .
