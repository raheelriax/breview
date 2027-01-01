#!/bin/bash
# Usage: build.sh CONTENTS_FOLDER. Builds BReview.app into it
set -euo pipefail
here=$(cd "$(dirname "$(realpath "$0")")" && pwd)
mkdir -p "$1/MacOS" "$1/Resources"
cp "$here/assets/Info.plist" "$1/"
cp "$here/assets/breview.icns" "$1/Resources/"
cd "$here/app"
blood build breview.main --release -o "$1/MacOS/breview"
codesign --force --sign - "$(dirname "$1")" 2>/dev/null
touch "$1/MacOS/breview"
