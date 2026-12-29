#!/bin/bash
# Usage: breview [OWNER/REPO#NUMBER], or "breview init" inside a repository to share its notes
# "breview install" adds BReview to the Applications folder, so Spotlight can open it
# Shows the repositories added in Settings, plus the one in the current folder
set -euo pipefail
here=$(cd "$(dirname "$(realpath "$0")")" && pwd)
export PATH="$HOME/.blood/bin:$PATH"
if [ "${1:-}" = version ]; then exec plutil -extract CFBundleShortVersionString raw "$here/assets/Info.plist"; fi
if [ -d "$here/app" ]; then
  venv="$here/service/.venv"
  bundle="$here/build.noindex/BReview.app/Contents"
else
  venv="$HOME/Library/Application Support/breview/venv"
  bundle="$here/BReview.app/Contents"
fi
python="$venv/bin/python"
[ ! -d "$here/app" ] || command -v blood >/dev/null || { echo "BReview is written in Blood. Install it first: curl -fsSL https://blood-lang.org/install.sh | sh" >&2; exit 1; }
if [ ! -x "$python" ] || ! cmp -s "$here/service/requirements.txt" "$venv/installed"; then
  echo "Setting up BReview, this takes a minute the first time"
  found=
  for name in python3.14 python3.13 python3.12 python3.11 python3; do
    if "$name" -I -c 'import sys; sys.exit(sys.version_info < (3, 11))' 2>/dev/null; then found=$name; break; fi
  done
  [ -n "$found" ] || { echo "BReview needs Python 3.11 or newer: brew install python" >&2; exit 1; }
  cd "$here/service"
  "$found" -I -m venv --clear "$venv"
  "$python" -I -m pip install -q --disable-pip-version-check -r "$here/service/requirements.txt"
  cp "$here/service/requirements.txt" "$venv/installed"
  cd "$OLDPWD"
fi
if [ "${1:-}" = install ]; then exec "$here/install.sh"; fi
if [ "${1:-}" = init ]; then shift; exec "$python" "$here/service/main.py" init "$PWD" "$@"; fi
port=$(mktemp)
service=
trap '[ -z "$service" ] || kill "$service"; rm "$port"' EXIT
[ ! -d "$here/app" ] || "$here/build.sh" "$bundle"
"$python" "$here/service/main.py" "$port" "$PWD" "${1:-}" & service=$!
until [ -s "$port" ]; do kill -0 "$service"; sleep 0.1; done
"$bundle/MacOS/breview" "$port" "$@"
