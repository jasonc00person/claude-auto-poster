#!/usr/bin/env bash
# setup.sh: gets the auto-poster ready on this computer. Claude runs it for you.
#
#   bash setup.sh             build the toolbox, create .env, set your time zone, then --check
#   bash setup.sh --save-key  save the Zernio API key you just copied (clipboard) into .env without
#                             ever printing it, then fill in your accounts. "--save-key -" reads the
#                             key from stdin instead (for when it was pasted into the chat)
#   bash setup.sh --accounts  re-read your connected accounts from Zernio into .env (after you
#                             connect a new one, or Zernio says "accounts do not belong to this user")
#   bash setup.sh --use <platform> <account id>   pick one account when a platform has several
#   bash setup.sh --check     what's ready, what's missing, and the next step
#   bash setup.sh --install   only the toolbox (autopost runs this by itself if it's missing)
#
# The toolbox lives in ONE folder, ~/.cache/auto-poster (set AUTO_POSTER_HOME to move it):
#   uv/       the tool that downloads Python (skipped when uv is already installed)
#   python/   a private copy of Python 3.12
#   venv/     faster-whisper (speech to text, runs on this computer), ffmpeg + ffprobe, time zones
# Nothing is installed system-wide and nothing asks for a password. Uninstall = delete that folder.
set -euo pipefail

SKILL="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ENV_FILE="$SKILL/.env"
AUTO_POSTER_HOME="${AUTO_POSTER_HOME:-$HOME/.cache/auto-poster}"
VENV="$AUTO_POSTER_HOME/venv"
export UV_CACHE_DIR="$AUTO_POSTER_HOME/uv-cache"
export UV_PYTHON_INSTALL_DIR="$AUTO_POSTER_HOME/python"
WHISPER_MODEL="${AUTO_POSTER_WHISPER_MODEL:-tiny.en}"
# The platforms this poster is built and tested for. Others connected in Zernio are left out.
PLATFORMS="instagram tiktok youtube linkedin facebook threads"

say() { printf '%s\n' "$*"; }
log() { printf '[setup] %s\n' "$*" >&2; }

case "$(uname -s)" in
  Darwin) OS=mac ;;
  MINGW* | MSYS* | CYGWIN*) OS=windows ;;
  *) OS=linux ;;
esac

venv_bin() { if [ -d "$VENV/Scripts" ]; then echo "$VENV/Scripts"; else echo "$VENV/bin"; fi; }
venv_py() {
  local b; b="$(venv_bin)"
  if [ -e "$b/python.exe" ]; then echo "$b/python.exe"; else echo "$b/python"; fi
}

find_uv() {
  command -v uv 2>/dev/null && return
  local c
  for c in "$AUTO_POSTER_HOME/uv/uv" "$AUTO_POSTER_HOME/uv/uv.exe"; do
    if [ -x "$c" ]; then echo "$c"; return; fi
  done
}

install_uv() {
  log "downloading uv (it fetches Python for the toolbox)"
  mkdir -p "$AUTO_POSTER_HOME/uv"
  if [ "$OS" = windows ]; then
    UV_UNMANAGED_INSTALL="$(cygpath -w "$AUTO_POSTER_HOME/uv")" \
      powershell.exe -NoProfile -ExecutionPolicy Bypass -Command "irm https://astral.sh/uv/install.ps1 | iex" >&2
  else
    curl -LsSf https://astral.sh/uv/install.sh | UV_UNMANAGED_INSTALL="$AUTO_POSTER_HOME/uv" sh >&2
  fi
}

install_toolbox() {
  if [ -e "$VENV/.ready" ]; then log "toolbox already built"; return; fi
  local UV PY BIN paths ff fp
  UV="$(find_uv || true)"
  if [ -z "$UV" ]; then install_uv; UV="$(find_uv || true)"; fi
  [ -n "$UV" ] || { log "could not install uv: check the internet connection and run setup again"; exit 1; }

  rm -rf "$VENV"   # a half-built toolbox (no .ready) is rebuilt from scratch
  log "building a private Python 3.12"
  "$UV" venv "$VENV" --python 3.12 --quiet >&2
  PY="$(venv_py)"
  log "installing speech-to-text, ffmpeg and time zones"
  # av 19 dropped an argument faster-whisper 1.2.1 still passes (open(metadata_errors=)), so every
  # transcript dies; 18.x works. Lift the pin once faster-whisper ships a release that handles it.
  "$UV" pip install --python "$PY" --quiet faster-whisper "av<19" static-ffmpeg tzdata tzlocal >&2

  log "fetching ffmpeg + ffprobe"
  paths="$("$PY" -c 'from static_ffmpeg import run; print("\n".join(run.get_or_fetch_platform_executables_else_raise()))' | tail -n 2)"
  ff="$(printf '%s\n' "$paths" | sed -n 1p)"
  fp="$(printf '%s\n' "$paths" | sed -n 2p)"
  if [ "$OS" = windows ]; then ff="$(cygpath -u "$ff")"; fp="$(cygpath -u "$fp")"; fi
  if [ ! -x "$ff" ] || [ ! -x "$fp" ]; then log "ffmpeg download failed: run setup again"; exit 1; fi
  BIN="$(venv_bin)"
  if [ "$OS" = windows ]; then
    cp -f "$ff" "$BIN/ffmpeg.exe"; cp -f "$fp" "$BIN/ffprobe.exe"
  else
    ln -sf "$ff" "$BIN/ffmpeg"; ln -sf "$fp" "$BIN/ffprobe"
  fi

  log "downloading the speech model ($WHISPER_MODEL, about 75 MB)"
  HF_HUB_DISABLE_PROGRESS_BARS=1 "$PY" -c \
    "import sys; from faster_whisper import WhisperModel; WhisperModel(sys.argv[1], device='cpu', compute_type='int8')" \
    "$WHISPER_MODEL" >&2
  touch "$VENV/.ready"
  log "toolbox ready"
}

ensure_env() {
  if [ ! -e "$ENV_FILE" ]; then cp "$SKILL/.env.example" "$ENV_FILE"; log "created .env (your private settings file)"; fi
  chmod 600 "$ENV_FILE" 2>/dev/null || true
}

env_get() {  # env_get KEY -> the value, or nothing (no Python needed)
  [ -e "$ENV_FILE" ] || return 0
  grep -E "^[[:space:]]*$1[[:space:]]*=" "$ENV_FILE" | head -n 1 | sed -E 's/^[^=]*=[[:space:]]*//; s/[[:space:]]+#.*$//; s/^["'\'']//; s/["'\'']$//; s/[[:space:]]*$//' | tr -d '\r'
}

env_set() {  # env_set KEY VALUE (replaces the line, or a commented-out one, else appends)
  "$(venv_py)" - "$ENV_FILE" "$1" "$2" <<'PY'
import re, sys
path, key, value = sys.argv[1:4]
with open(path, encoding="utf-8") as f:
    lines = f.read().splitlines()
pat = re.compile(r"^\s*#?\s*" + re.escape(key) + r"\s*=")
for i, line in enumerate(lines):
    if pat.match(line):
        lines[i] = f"{key}={value}"
        break
else:
    lines.append(f"{key}={value}")
with open(path, "w", encoding="utf-8", newline="\n") as f:
    f.write("\n".join(lines) + "\n")
PY
}

set_timezone() {
  [ -z "$(env_get ZERNIO_TIMEZONE)" ] || return 0
  local tz
  tz="$("$(venv_py)" -c 'import tzlocal; print(tzlocal.get_localzone_name() or "")' 2>/dev/null || true)"
  if [ -n "$tz" ]; then env_set ZERNIO_TIMEZONE "$tz"; log "time zone: $tz"; fi
}

read_clipboard() {
  case "$OS" in
    mac) pbpaste ;;
    windows) powershell.exe -NoProfile -Command Get-Clipboard ;;
    linux)
      if command -v wl-paste >/dev/null 2>&1; then wl-paste -n
      elif command -v xclip >/dev/null 2>&1; then xclip -o -selection clipboard
      elif command -v xsel >/dev/null 2>&1; then xsel -ob
      else return 1; fi ;;
  esac
}

save_key() {  # save_key      -> from the clipboard
  install_toolbox; ensure_env   # save_key -    -> from stdin (when the user pasted the key into the chat)
  local key
  if [ "${1:-}" = "-" ]; then key="$(tr -d '[:space:]')"
  else key="$(read_clipboard 2>/dev/null | tr -d '[:space:]' || true)"; fi
  case "$key" in
    sk_????????????????????*) ;;
    *)
      say "NO KEY: that isn't a Zernio API key (they start with sk_)."
      say "Copy the key again (or make a new one) and run --save-key again, or paste it into .env after ZERNIO_API_KEY= and save."
      exit 1 ;;
  esac
  local before; before="$(env_get ZERNIO_API_KEY)"
  env_set ZERNIO_API_KEY "$key"
  if ! bash "$SKILL/scripts/autopost" --list-accounts >/dev/null 2>&1; then
    env_set ZERNIO_API_KEY "$before"   # never trade a working key for a rejected one
    say "ZERNIO SAID NO: Zernio didn't accept that key (or couldn't be reached), so it was not saved."
    say "Make a new key in Zernio, copy it, and run --save-key again."
    exit 1
  fi
  say "Saved the Zernio key (ending ...$(printf '%s' "$key" | tail -c 4)) to .env."
  fill_accounts
}

fill_accounts() {
  [ -n "$(env_get ZERNIO_API_KEY)" ] || { say "NO KEY YET: run --save-key first."; exit 1; }
  local listing
  if ! listing="$(bash "$SKILL/scripts/autopost" --list-accounts 2>&1)"; then
    say "ZERNIO SAID NO: the key was rejected or Zernio couldn't be reached. Last lines:"
    printf '%s\n' "$listing" | tail -n 3
    exit 1
  fi
  "$(venv_py)" - "$ENV_FILE" "$PLATFORMS" "$listing" <<'PY'
import re, sys
path, supported, listing = sys.argv[1], sys.argv[2].split(), sys.argv[3]
found = {}  # platform -> [(id, name)]
for line in listing.splitlines():
    m = re.match(r"^ZERNIO_ACCOUNT_([A-Z0-9_]+)=(\S*)\s*(?:#\s*[^:]*:\s*(.*))?$", line.strip())
    if m and m.group(2):
        found.setdefault(m.group(1).lower(), []).append((m.group(2), (m.group(3) or "").strip()))
with open(path, encoding="utf-8") as f:
    lines = f.read().splitlines()

def current(key):
    for l in lines:
        if re.match(r"^\s*" + key + r"\s*=", l):
            return re.split(r"\s+#", l.split("=", 1)[1].strip(), maxsplit=1)[0].strip("\"'")
    return ""

def put(key, value):
    pat = re.compile(r"^\s*#?\s*" + key + r"\s*=")
    for i, l in enumerate(lines):
        if pat.match(l):
            lines[i] = f"{key}={value}"
            return
    lines.append(f"{key}={value}")

ready, choose = [], []
for p in supported:
    key, accts, now = f"ZERNIO_ACCOUNT_{p.upper()}", found.get(p, []), current(f"ZERNIO_ACCOUNT_{p.upper()}")
    ids = [a for a, _ in accts]
    if not accts:
        if now:
            put(key, "")
            print(f"- {p}: no longer connected in Zernio, removed")
        continue
    if now in ids:
        pick = now
    elif len(accts) == 1:
        pick = ids[0]
        put(key, pick)
    else:
        put(key, "")
        choose.append((p, accts))
        continue
    ready.append(f"{p} ({dict(accts)[pick] or pick})")
with open(path, "w", encoding="utf-8", newline="\n") as f:
    f.write("\n".join(lines) + "\n")

others = sorted(set(found) - set(supported))
if ready:
    print("Posting to: " + ", ".join(ready))
for p, accts in choose:
    print(f"CHOOSE {p}: you have {len(accts)} {p} accounts connected. Ask which one, then run: "
          f"bash .claude/skills/auto-poster/scripts/setup.sh --use {p} <id>")
    for a, name in accts:
        print(f"    {name or '(no name)'}: {a}")
if others:
    print("Left out (this poster isn't built for them): " + ", ".join(others))
if not found:
    print("NO ACCOUNTS: nothing is connected in Zernio yet. Connect Instagram, TikTok, etc. in Zernio, then run --accounts.")
    sys.exit(1)
PY
}

use_account() {  # --use <platform> <id>
  local p="${1:-}" id="${2:-}"
  case " $PLATFORMS " in *" $p "*) ;; *) say "unknown platform: $p (one of: $PLATFORMS)"; exit 1 ;; esac
  [ -n "$id" ] || { say "usage: setup.sh --use <platform> <account id>"; exit 1; }
  env_set "ZERNIO_ACCOUNT_$(printf '%s' "$p" | tr '[:lower:]' '[:upper:]')" "$id"
  say "$p will post to account $id."
}

check() {
  local next="" key tz p v targets=""
  if [ -e "$VENV/.ready" ]; then say "✓ toolbox: Python, ffmpeg and speech-to-text are installed"
  else say "✗ toolbox: not built yet"; next="run: bash .claude/skills/auto-poster/scripts/setup.sh"; fi

  key="$(env_get ZERNIO_API_KEY)"
  if [ -n "$key" ]; then say "✓ Zernio key saved (ending ...$(printf '%s' "$key" | tail -c 4))"
  else
    say "✗ Zernio key: not saved yet"
    [ -n "$next" ] || next="the user makes a free Zernio account, connects their socials and copies an API key; then run: bash .claude/skills/auto-poster/scripts/setup.sh --save-key"
  fi

  for p in $PLATFORMS; do
    v="$(env_get "ZERNIO_ACCOUNT_$(printf '%s' "$p" | tr '[:lower:]' '[:upper:]')")"
    [ -z "$v" ] || targets="${targets:+$targets, }$p"
  done
  if [ -n "$targets" ]; then say "✓ posting to: $targets"
  else
    say "✗ accounts: none filled in"
    [ -n "$next" ] || next="connect at least one social account in Zernio, then run: bash .claude/skills/auto-poster/scripts/setup.sh --accounts"
  fi

  tz="$(env_get ZERNIO_TIMEZONE)"
  if [ -n "$tz" ]; then say "✓ time zone: $tz (for scheduled posts)"; else say "· time zone: not set (only needed to schedule posts)"; fi

  if [ -z "$next" ]; then say "READY"; else say "NOT READY. Next: $next"; fi
}

case "${1:-}" in
  "") install_toolbox; ensure_env; set_timezone; check ;;
  --install) install_toolbox ;;
  --save-key) save_key "${2:-}"; check ;;
  --accounts) install_toolbox; ensure_env; fill_accounts; check ;;
  --use) install_toolbox; ensure_env; use_account "${2:-}" "${3:-}" ;;
  --check) check ;;
  *) awk 'NR > 1 && /^#/ { print; next } NR > 1 { exit }' "$0"; exit 1 ;;
esac
