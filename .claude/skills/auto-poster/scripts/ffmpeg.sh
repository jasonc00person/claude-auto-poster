#!/usr/bin/env bash
# ffmpeg.sh: the toolbox's own ffmpeg, for the re-encode recipes in SKILL.md.
#   bash .claude/skills/auto-poster/scripts/ffmpeg.sh -i in.mp4 ... out.mp4
set -euo pipefail
. "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/env.sh"
exec ffmpeg "$@"
