#!/bin/bash
# Usage: breview [OWNER/REPO#NUMBER], or "breview init" inside a repository to share its notes
# Shows the repositories added in Settings, plus the one in the current folder
set -euo pipefail
here=$(cd "$(dirname "$(realpath "$0")")" && pwd)
export PATH="$HOME/.blood/bin:$PATH"
python="$here/service/.venv/bin/python"
[ -x "$python" ] || { echo "Set up the service first, see README.md" >&2; exit 1; }
if [ "${1:-}" = init ]; then shift; exec "$python" "$here/service/setup.py" "$PWD" "$@"; fi
bundle="$here/build/breview.app/Contents"
mkdir -p "$bundle/MacOS" "$bundle/Resources"
cp "$here/assets/Info.plist" "$bundle/"
cp "$here/assets/breview.icns" "$bundle/Resources/"
port=$(mktemp)
service=
trap '[ -z "$service" ] || kill "$service"; rm "$port"' EXIT
(cd "$here/breview" && blood build breview.main --release -o "$bundle/MacOS/breview")
"$python" "$here/service/server.py" "$port" "$PWD" "${1:-}" & service=$!
until [ -s "$port" ]; do kill -0 "$service"; sleep 0.1; done
"$bundle/MacOS/breview" "$port" "$@"
