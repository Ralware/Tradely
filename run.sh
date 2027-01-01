#!/usr/bin/env bash
set -euo pipefail
root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
for candidate in python3.12 python3.13 python3.14 python3.11 python3 python py; do
    if command -v "$candidate" >/dev/null 2>&1 && "$candidate" -c 'import sys; sys.exit(sys.version_info < (3, 11))' >/dev/null 2>&1; then
        exec "$candidate" "$root/scripts/start_tradely.py" "$@"
    fi
done
echo "[Tradely] Python was not found. Install Python 3.12 or a supported alternative." >&2
exit 1
