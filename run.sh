#!/bin/bash
# Usage: breview [OWNER/REPO#NUMBER], or "breview init" inside a repository to share its notes
# "breview install" adds it to the Applications folder, so Spotlight can open it
# Shows the repositories added in Settings, plus the one in the current folder
set -euo pipefail
here=$(cd "$(dirname "$(realpath "$0")")" && pwd)
export PATH="$HOME/.blood/bin:$PATH"
python="$here/service/.venv/bin/python"
if [ "${1:-}" = install ]; then exec "$here/install.sh"; fi
command -v blood >/dev/null || { echo "breview is written in Blood. Install it first: curl -fsSL https://blood-lang.org/install.sh | sh" >&2; exit 1; }
if ! cmp -s "$here/service/requirements.txt" "$here/service/.venv/installed"; then
  echo "Setting up breview, this takes a minute the first time"
  found=
  for name in python3.14 python3.13 python3.12 python3.11 python3; do
    if "$name" -I -c 'import sys; sys.exit(sys.version_info < (3, 11))' 2>/dev/null; then found=$name; break; fi
  done
  [ -n "$found" ] || { echo "breview needs Python 3.11 or newer: brew install python" >&2; exit 1; }
  cd "$here/service"
  "$found" -I -m venv --clear "$here/service/.venv"
  "$python" -I -m pip install -q --disable-pip-version-check -r "$here/service/requirements.txt"
  cp "$here/service/requirements.txt" "$here/service/.venv/installed"
  cd "$OLDPWD"
fi
if [ "${1:-}" = init ]; then shift; exec "$python" "$here/service/main.py" init "$PWD" "$@"; fi
bundle="$here/build.noindex/breview.app/Contents"
mkdir -p "$bundle/MacOS" "$bundle/Resources"
cp "$here/assets/Info.plist" "$bundle/"
cp "$here/assets/breview.icns" "$bundle/Resources/"
port=$(mktemp)
service=
trap '[ -z "$service" ] || kill "$service"; rm "$port"' EXIT
(cd "$here/app" && blood build breview.main --release -o "$bundle/MacOS/breview")
"$python" "$here/service/main.py" "$port" "$PWD" "${1:-}" & service=$!
until [ -s "$port" ]; do kill -0 "$service"; sleep 0.1; done
"$bundle/MacOS/breview" "$port" "$@"
