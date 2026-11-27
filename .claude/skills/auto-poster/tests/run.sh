#!/usr/bin/env bash
# Runs every gate and failure path of post_to_zernio.py against a local mock Zernio
# (no real account is touched, about 10 s). Run it after any change to the script:
#   bash .claude/skills/auto-poster/tests/run.sh
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
. "$HERE/../scripts/env.sh"
exec python "$HERE/test_post_to_zernio.py" "$@"
