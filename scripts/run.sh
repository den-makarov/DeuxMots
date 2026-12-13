#!/bin/sh
# Run in the foreground; HOST and PORT can be overridden in the environment.
set -eu
cd "$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
exec python3 -m http.server "${PORT:-8000}" --bind "${HOST:-0.0.0.0}"
