#!/bin/bash
# Usage: breview uninstall [--all]. Removes BReview, and with --all also your settings, answers and drafts
set -euo pipefail
here=$(cd "$(dirname "$(realpath "$0")")" && pwd)
cache="$HOME/.cache/breview"
paths=("$HOME/Applications/BReview.app" "$HOME/Library/Application Support/breview" "$HOME/Library/Logs/breview.log" "$cache/update.log")
running=(pgrep -f "/BReview.app/Contents/MacOS/breview ")
if [ "$(uname)" != Darwin ]; then
  data="${XDG_DATA_HOME:-$HOME/.local/share}"
  paths=("$data/applications/breview.desktop" "$data/breview" "$cache/update.log")
  running=(pgrep -x breview)
fi
case "$*" in
  "") paths+=("$cache/repos" "$cache/index" "$cache/worktrees" "$cache/others") ;;
  --all) paths+=("$HOME/.config/breview" "$cache") ;;
  *) echo "Usage: breview uninstall [--all]" >&2; exit 1 ;;
esac
if "${running[@]}" >/dev/null; then echo "Quit BReview first, then run this again" >&2; exit 1; fi

echo "This deletes:"
for path in "${paths[@]}"; do if [ -e "$path" ]; then echo "  $path"; fi; done
case "$here" in */Cellar/breview/*) brewed=yes; echo "  the Homebrew package breview" ;; *) brewed= ;; esac
if [ "$*" = --all ]; then
  echo "Your settings, saved answers, chats and comments you have not submitted are lost for good."
else
  echo "Your settings, saved answers, chats and unsent comments are kept. To delete them too: breview uninstall --all"
fi
read -r -p "Continue? [y/N] " answer || true
case "$answer" in y | Y | yes) ;; *) echo "Nothing was deleted"; exit 1 ;; esac

rm -rf "${paths[@]}"
if [ -n "$brewed" ]; then exec brew uninstall breview; fi
echo "Done. To finish, delete the folder $here and the link you made to its run.sh, such as ~/.local/bin/breview"
