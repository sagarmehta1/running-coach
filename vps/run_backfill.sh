#!/bin/bash
# One-off full-history backfill into ~/.garmin-givemydata/garmin.db on the box.
# Detached (setsid) so it survives SSH disconnect. Logs to ~/logs/backfill.log.
LOG="$HOME/logs/backfill.log"
BIN="$HOME/.local/share/uv/tools/garmin-givemydata/bin/garmin-givemydata"
cd "$HOME" || exit 1
unset DISPLAY
echo "===== $(date -Is) backfill start (--since 2024-08-15 --no-trackpoints --visible) =====" > "$LOG"
setsid "$BIN" --since 2024-08-15 --no-trackpoints --visible >> "$LOG" 2>&1 < /dev/null &
echo "PID $!" | tee -a "$LOG"
