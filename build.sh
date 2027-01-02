#!/bin/bash
# Usage: build.sh FOLDER. Builds into it: the contents of BReview.app on a Mac, or else the program alone
set -euo pipefail
here=$(cd "$(dirname "$(realpath "$0")")" && pwd)
if [ "$(uname)" != Darwin ]; then
  mkdir -p "$1"
  cd "$here/app"
  blood build breview.main --release -o "$1/breview"
  exec touch "$1/breview"
fi
mkdir -p "$1/MacOS" "$1/Resources"
cp "$here/assets/Info.plist" "$1/"
cp "$here/assets/breview.icns" "$1/Resources/"
cd "$here/app"
blood build breview.main --release -o "$1/MacOS/breview"
codesign --force --sign - "$(dirname "$1")" 2>/dev/null
touch "$1/MacOS/breview"
