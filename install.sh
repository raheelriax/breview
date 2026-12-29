#!/bin/bash
# Usage: breview install. Adds breview to the Applications folder, so Spotlight can open it
set -euo pipefail
here=$(cd "$(dirname "$(realpath "$0")")" && pwd)
target="$HOME/Applications/breview.app"
mkdir -p "$target/Contents/MacOS" "$target/Contents/Resources"
cp "$here/assets/breview.icns" "$target/Contents/Resources/"
cp "$here/assets/Info.plist" "$target/Contents/"
plutil -replace CFBundleIdentifier -string io.github.raheelriax.breview.launcher "$target/Contents/Info.plist"
plutil -replace LSUIElement -bool true "$target/Contents/Info.plist"
{
  echo '#!/bin/bash'
  printf 'export PATH=%q\nhere=%q\n' "$PATH" "$here"
  cat <<'LAUNCHER'
app="$here/build.noindex/breview.app"
log="$HOME/Library/Logs/breview.log"
if pgrep -f "^$app/Contents/MacOS/breview " >/dev/null; then exec open "$app"; fi
cd "$HOME"
if ! "$here/run.sh" >"$log" 2>&1; then
  osascript -e 'on run argv' -e 'display alert "breview could not start" message (item 1 of argv) as critical' -e 'end run' "$(tail -n 5 "$log")"
fi
LAUNCHER
} > "$target/Contents/MacOS/breview"
chmod +x "$target/Contents/MacOS/breview"
codesign --force --sign - "$target" 2>/dev/null
/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister -f "$target"
echo "Installed $target. Press Cmd+Space and type breview."
