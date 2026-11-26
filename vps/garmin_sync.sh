#!/bin/bash
# Nightly Garmin sync for cron. Pulls last 7 days, no trackpoints, via the
# seleniumbase CDP-mode login fix (needs --visible + no DISPLAY so the shim's
# managed Xvfb is used). Appends to ~/logs/garmin_sync.log.
LOG="$HOME/logs/garmin_sync.log"
BIN="$HOME/.local/share/uv/tools/garmin-givemydata/bin/garmin-givemydata"
cd "$HOME" || exit 1
unset DISPLAY
echo "===== $(date -Is) nightly sync start (--days 7 --no-trackpoints --visible) =====" >> "$LOG"
"$BIN" --days 7 --no-trackpoints --visible >> "$LOG" 2>&1
echo "===== $(date -Is) nightly sync exit=$? =====" >> "$LOG"
# Keep the log from growing without bound: retain the last 2000 lines.
tail -n 2000 "$LOG" > "$LOG.tmp" 2>/dev/null && mv "$LOG.tmp" "$LOG"
