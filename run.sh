#!/bin/bash
# Usage: breview [OWNER/REPO#NUMBER], or "breview init" inside a repository to share its notes
# "breview install" adds BReview to the Applications folder, so Spotlight can open it. "breview uninstall" removes it again
# Shows the repositories added in Settings, plus the one in the current folder
set -euo pipefail
here=$(cd "$(dirname "$(realpath "$0")")" && pwd)
export PATH="$HOME/.blood/bin:$PATH"
if [ "${1:-}" = version ]; then exec sed -n 's/.*<key>CFBundleShortVersionString<\/key><string>\(.*\)<\/string>.*/\1/p' "$here/assets/Info.plist"; fi
mac=
data="${XDG_DATA_HOME:-$HOME/.local/share}"
if [ "$(uname)" = Darwin ]; then mac=yes data="$HOME/Library/Application Support"; fi
if [ "${1:-}" = uninstall ]; then shift; exec "$here/uninstall.sh" "$@"; fi
if [ -d "$here/app" ]; then
  venv="$here/service/.venv"
  built="$here/build.noindex"
else
  venv="$data/breview/venv"
  built="$here"
fi
if [ -n "$mac" ]; then bundle="$built/BReview.app/Contents" program="$built/BReview.app/Contents/MacOS/breview"; else bundle="$built" program="$built/breview"; fi
python="$venv/bin/python"
[ ! -d "$here/app" ] || command -v blood >/dev/null || { echo "BReview is written in Blood. Install it first: curl -fsSL https://blood-lang.org/install.sh | sh" >&2; exit 1; }
if [ ! -x "$python" ] || ! cmp -s "$here/service/requirements.txt" "$venv/installed"; then
  echo "Setting up BReview, this takes a minute the first time"
  found=
  for name in python3.14 python3.13 python3.12 python3.11 python3; do
    if "$name" -I -c 'import sys; sys.exit(sys.version_info < (3, 11))' 2>/dev/null; then found=$name; break; fi
  done
  [ -n "$found" ] || { echo "BReview needs Python 3.11 or newer, with venv" >&2; exit 1; }
  cd "$here/service"
  "$found" -I -m venv --clear "$venv"
  "$python" -I -m pip install -q --disable-pip-version-check --require-hashes --only-binary :all: -r "$here/service/requirements.txt"
  cp "$here/service/requirements.txt" "$venv/installed"
  cd "$OLDPWD"
fi
if [ "${1:-}" = install ]; then exec "$here/install.sh"; fi
if [ "${1:-}" = init ]; then shift; exec "$python" "$here/service/main.py" init "$PWD" "$@"; fi
if [ -d "$here/app" ] && { [ ! -x "$program" ] || [ -n "$(find "$here/app" "$here/assets" -newer "$program" -print -quit)" ]; }; then
  if [ ! -t 1 ]; then
    if [ -n "$mac" ]; then osascript -e 'display notification "Building the new version. It opens in a few seconds." with title "BReview"' || true
    else notify-send BReview "Building the new version. It opens in a few seconds." 2>/dev/null || true; fi
  fi
  "$here/build.sh" "$bundle"
fi
theme=$(sed -n 's/.*"theme": *"\([a-z_-]*\)".*/\1/p' "$HOME/.config/breview/config.json" 2>/dev/null | head -n 1) || theme=
window() { if [ -d "$here/lib" ]; then LD_LIBRARY_PATH="$here/lib" exec "$program" "$@"; else exec "$program" "$@"; fi; }
port=$(mktemp)
service= app=
trap 'kill $service $app 2>/dev/null; rm -f "$port"' EXIT
"$python" "$here/service/main.py" "$port" "$PWD" "${1:-}" & service=$!
if [ -n "${BREVIEW_RESTARTED:-}" ]; then window "$port" "$theme" & app=$!; else window "$port" "$theme" "$@" & app=$!; fi
until [ -s "$port" ] || ! kill -0 "$app" 2>/dev/null; do kill -0 "$service" 2>/dev/null || exit 1; sleep 0.1; done
status=0
wait "$app" || status=$?
[ "$status" = 75 ] || exit "$status"
kill "$service" 2>/dev/null || true
rm -f "$port"
if [ -e "$here/.git" ] && [ "$(git -C "$here" branch --show-current)" = main ]; then
  release=$(git -C "$here" show-ref --verify --hash refs/breview/release 2>/dev/null) && git -C "$here" merge -q --ff-only "$release" || true
fi
if [ -e "$here/package" ] && [ -d "$here/next" ]; then
  wait "$service" 2>/dev/null || true
  rm -rf "$here/previous"
  if old=$(mktemp -d "$here.XXXXXX"); then
    mv "$here" "$old/was" && { mv "$old/was/next" "$here" || mv "$old/was" "$here"; } || true
    [ ! -d "$old/was" ] || mv "$old/was" "$here/previous"
    rmdir "$old"
  fi
fi
case "$here" in */Cellar/breview/*/libexec) here="${here%/Cellar/*}/opt/breview/libexec" ;; esac
# The app brings its own tabs back, so it is not told again which pull request to open
BREVIEW_RESTARTED=1 exec "$here/run.sh" "$@"
