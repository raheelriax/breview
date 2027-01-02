#!/bin/bash
# Usage: notice.sh RUN TARGET ARGUMENTS. Passes on what notify-send says. Once BReview has quit, a click starts it again
run=$1 target=$2
shift 2
trap '' PIPE
stdbuf -oL notify-send "$@" | while read -r line; do
  echo "$line" 2>/dev/null && continue
  if [ "$line" = default ]; then env -u BREVIEW_RESTARTED "$run" ${target:+"$target"} </dev/null >/dev/null 2>&1; fi
done
exit "${PIPESTATUS[0]}"
