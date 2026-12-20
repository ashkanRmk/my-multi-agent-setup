#!/usr/bin/env bash
set -euo pipefail

if [[ $(uname -s) != Linux ]]; then
    printf '%s\n' 'The Warp uninstaller requires Linux. On macOS, use uninstall.sh.' >&2
    exit 1
fi
if ! command -v python3 >/dev/null || ! python3 -IB -c 'import tomllib' 2>/dev/null; then
    printf '%s\n' 'The Linux uninstaller requires Python 3.11 or newer on PATH.' >&2
    exit 1
fi
checkout=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
exec python3 -IB "$checkout/warp/uninstall.py" "$@"
