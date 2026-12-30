#!/bin/bash
# Usage: breview install. Adds BReview to the Applications folder, so Spotlight can open it
set -euo pipefail
here=$(cd "$(dirname "$(realpath "$0")")" && pwd)
case "$here" in */Cellar/breview/*/libexec) here="${here%/Cellar/*}/opt/breview/libexec" ;; esac
if [ -d "$here/app" ]; then app="$here/build.noindex/BReview.app"; else app="$here/BReview.app"; fi
target="$HOME/Applications/BReview.app"
rm -rf "$target"
mkdir -p "$target/Contents/MacOS" "$target/Contents/Resources"
cp "$here/assets/breview.icns" "$target/Contents/Resources/"
cp "$here/assets/Info.plist" "$target/Contents/"
plutil -replace CFBundleIdentifier -string io.github.raheelriax.breview.launcher "$target/Contents/Info.plist"
plutil -replace LSUIElement -bool true "$target/Contents/Info.plist"
{
  echo '#!/bin/bash'
  printf 'export PATH=%q\nhere=%q\napp=%q\n' "$PATH" "$here" "$app"
  cat <<'LAUNCHER'
log="$HOME/Library/Logs/breview.log"
any=$(realpath "$app")
case "$any" in */Cellar/breview/*) any="${any%/Cellar/*}/Cellar/breview/[^/]*/libexec/BReview.app" ;; esac
opened=$(pgrep -f "^$any/Contents/MacOS/breview " | head -n 1)
if [ -n "$opened" ]; then opened=$(ps -o comm= -p "$opened"); exec open "${opened%/Contents/*}"; fi
cd "$HOME"
if ! "$here/run.sh" >"$log" 2>&1; then
  osascript -e 'on run argv' -e 'display alert "BReview could not start" message (item 1 of argv) as critical' -e 'end run' "$(tail -n 5 "$log")"
fi
LAUNCHER
} > "$target/Contents/MacOS/breview"
chmod +x "$target/Contents/MacOS/breview"
codesign --force --sign - "$target" 2>/dev/null
/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister -f "$target"
echo "Installed $target. Press Cmd+Space and type BReview."
