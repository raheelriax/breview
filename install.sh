#!/bin/bash
# Usage: breview install. Adds BReview to the apps of this computer, so Spotlight or the app menu can open it
set -euo pipefail
here=$(cd "$(dirname "$(realpath "$0")")" && pwd)
if [ "$(uname)" != Darwin ]; then
  data="${XDG_DATA_HOME:-$HOME/.local/share}"
  start="$data/breview/start" entry="$data/applications/breview.desktop"
  mkdir -p "$data/breview" "$data/applications"
  cp "$here/assets/logo.png" "$data/breview/logo.png"
  {
    echo '#!/bin/bash'
    printf 'export PATH=%q\nhere=%q\nlog=%q\n' "$PATH" "$here" "$data/breview/breview.log"
    cat <<'LAUNCHER'
tell() { notify-send BReview "$1" 2>/dev/null || true; }
if pgrep -x breview >/dev/null; then tell "BReview is already open."; exit; fi
cd "$HOME"
"$here/run.sh" >"$log" 2>&1 || tell "BReview could not start: $(tail -n 5 "$log")"
LAUNCHER
  } > "$start"
  chmod +x "$start"
  printf '[Desktop Entry]\nType=Application\nName=BReview\nComment=Review pull requests next to your own agent\nExec="%s"\nIcon=%s\nTerminal=false\nCategories=Development;\n' "$start" "$data/breview/logo.png" > "$entry"
  echo "Installed $entry. Open BReview from your app menu."
  exit
fi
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
