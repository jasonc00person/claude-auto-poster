#!/usr/bin/env bash
# Transcribe a video for post captions with faster-whisper.
#
# Runs inside the private toolbox setup.sh builds (~/.cache/auto-poster): its own
# Python, ffmpeg and faster-whisper, so nothing has to be installed by hand.
# Speech-to-text runs on this computer: the video's audio is never uploaded for it.
# Model defaults to tiny.en (~75 MB, fast, plenty for a caption). Override with
# AUTO_POSTER_WHISPER_MODEL=base.en / small.en for more accuracy at more time.
#
# First run on a machine (if setup.sh hasn't run yet): builds the toolbox first.
# Later runs: a 90-second reel transcribes in a few seconds (fw_fast.py, beside this
# script, uses the GPU when the machine has one).
#
# Usage: transcribe_for_caption.sh <local-video-path-or-direct-url> [output.txt]
#
# If output.txt is omitted, the transcript is written to a fresh mktemp file
# (mode 600, owned by this user) and its path is printed on stdout. Do NOT
# default to a shared fixed path like /tmp/something.txt: anyone with write
# access to /tmp could pre-seed it and inject content into your posts.

set -euo pipefail

VIDEO="${1:?usage: transcribe_for_caption.sh <local-video-path-or-direct-url> [output.txt]}"
OUT="${2:-}"

HERE="$(cd "$(dirname "$0")" && pwd)"
. "$HERE/env.sh"   # puts the toolbox's python + ffmpeg first on PATH (builds it if missing)

# Session-scoped work dir (mode 700, this user only).
WORK="$(mktemp -d "${TMPDIR:-/tmp}/auto-poster.XXXXXXXX")"
chmod 700 "$WORK"
trap 'rm -rf "$WORK"' EXIT

# Output: caller's path, or a fresh private temp file that survives cleanup.
if [ -z "$OUT" ]; then
  OUT="$(mktemp "${TMPDIR:-/tmp}/auto-poster-transcript.XXXXXXXX")"   # mktemp = mode 600
fi

MODEL="${AUTO_POSTER_WHISPER_MODEL:-tiny.en}"
log() { printf '[auto-poster] %s\n' "$*" >&2; }

# Resolve input: download if URL, otherwise must be a local file.
INPUT="$VIDEO"
case "$VIDEO" in
  http://*|https://*)
    INPUT="$WORK/source.mp4"
    curl -L --fail --silent --show-error "$VIDEO" -o "$INPUT"
    ;;
esac
if [ ! -f "$INPUT" ]; then
  log "video not found: $INPUT"
  exit 1
fi

# 16 kHz mono wav: ~50x smaller than the source video, and what whisper wants.
AUDIO="$WORK/audio.wav"
ffmpeg -nostdin -y -loglevel error -i "$INPUT" -vn -ac 1 -ar 16000 -c:a pcm_s16le "$AUDIO"

log "transcribing (model=$MODEL)"
python - "$HERE" "$AUDIO" "$OUT" "$MODEL" <<'PY'
import sys
sys.path.insert(0, sys.argv[1]); sys.dont_write_bytecode = True  # no __pycache__ beside the scripts
import fw_fast  # picks the fastest lane on this machine: NVIDIA GPU > Apple GPU > CPU

audio, out_file, model_name = sys.argv[2:]
segments, _info, _device = fw_fast.transcribe(audio, model_name)
text = " ".join(seg["text"] for seg in segments).strip()
with open(out_file, "w", encoding="utf-8") as f:
    f.write(text + "\n")
PY

echo "$OUT"
