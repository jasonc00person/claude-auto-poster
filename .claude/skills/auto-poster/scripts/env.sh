# Sourced by autopost and transcribe_for_caption.sh (never run on its own).
# Puts the private toolbox that setup.sh builds (its own Python, ffmpeg, ffprobe and
# speech-to-text) first on PATH, and builds it first if it isn't there yet.

AUTO_POSTER_HOME="${AUTO_POSTER_HOME:-$HOME/.cache/auto-poster}"
export AUTO_POSTER_HOME
export UV_CACHE_DIR="$AUTO_POSTER_HOME/uv-cache"
export UV_PYTHON_INSTALL_DIR="$AUTO_POSTER_HOME/python"

if [ ! -e "$AUTO_POSTER_HOME/venv/.ready" ]; then
  echo "[auto-poster] first run: building the toolbox (one time, a few minutes)" >&2
  bash "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/setup.sh" --install >&2
fi

if [ -d "$AUTO_POSTER_HOME/venv/Scripts" ]; then
  export PATH="$AUTO_POSTER_HOME/venv/Scripts:$AUTO_POSTER_HOME/uv:$PATH"   # Windows
else
  export PATH="$AUTO_POSTER_HOME/venv/bin:$AUTO_POSTER_HOME/uv:$PATH"
fi
