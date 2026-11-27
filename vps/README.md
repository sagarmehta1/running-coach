# VPS Garmin sync — recovery kit

Autonomous Garmin Connect → SQLite mirror running on the Hetzner box
(`devbox`, user `sagar`, tz `America/New_York`). This folder is the recovery
kit: if the box is wiped, these files + the recipe below rebuild it.

## What runs on the box
- **`garmin-givemydata`** (uv tool) authenticates to Garmin via seleniumbase
  UC mode (real Chrome, beats Cloudflare) and pulls activities + health into
  `~/.garmin-givemydata/garmin.db`. FIT files land in `~/.garmin-givemydata/fit/`
  as `<date>_<activity_id>_<loc>_Running.zip` (filename id == DB `activity_id`).
- A **nightly cron** pulls the last 7 days.

## Files here
| file | box location | purpose |
|---|---|---|
| `sitecustomize.py` | `…/garmin-givemydata/lib/python3.12/site-packages/sitecustomize.py` | **The login fix.** Patches `seleniumbase.Driver`: (a) starts a managed Xvfb display, and (b) replaces `uc_open_with_reconnect` with a CDP recipe — open via `uc_open_with_cdp_mode` → GUI-click the Cloudflare Turnstile (`uc_gui_click_captcha`) → `connect()` back to webdriver. Without it, login crashes on the headless box (2nd chromedriver `service.start()` dies). |
| `garmin_sync.sh` | `~/garmin_sync.sh` | Nightly wrapper: `--days 7 --no-trackpoints --visible`, logs to `~/logs/garmin_sync.log` (self-trims to 2000 lines). |
| `run_backfill.sh` | `~/run_backfill.sh` | One-off full-history backfill (`--since 2024-08-15 --no-trackpoints --visible`), detached via `setsid` so it survives SSH disconnect. |
| `query_run.py` | `~/query_run.py` | **Fast read-only** run lookup from the mirror, by date or activity id. No network/login. Prints a sync-health banner first. `python query_run.py 2026-11-26` |
| `check_sync_health.py` | `~/check_sync_health.py` | Failure visibility. `--write <rc>` (called by `garmin_sync.sh`) records `~/garmin_sync_status.json` + appends `~/logs/sync_health.log`. No args → prints a health verdict and exits 1 if the last nightly sync failed or is >26h stale. |
| `sub7.py` | `~/sub7.py` | Parse a race FIT zip for per-second pace analysis (longest sub-7 stretch, etc.). Needs `fitparse`. `python sub7.py <fit_zip>` |

## Crontab
```
30 4 * * * /home/sagar/garmin_sync.sh
```
Box tz is `America/New_York` → **4:30 AM ET** daily. Install with `crontab -e`
(or `echo '…' | crontab -`). Daemon: `systemctl is-active cron`.

## Run requirements (important)
Run the tool with `--visible` **and `DISPLAY` unset** so the shim's managed
Xvfb is used (the wrappers already `unset DISPLAY`). The tool reads
`GARMIN_EMAIL` / `GARMIN_PASSWORD` from `~/.garmin-givemydata/.env`.

## Rebuild after a wipe
1. System deps: Python 3.12, Google Chrome (was v158), `xvfb`.
2. `uv tool install garmin-givemydata`
3. Ensure `pyautogui` (0.9.54, for the Turnstile click) and `fitparse` are in the tool venv.
4. Create `~/.garmin-givemydata/.env` with `GARMIN_EMAIL=` and `GARMIN_PASSWORD=`.
   **Sagar types the password himself (`read -s`); Claude never sees or stores it.**
5. Copy `sitecustomize.py` into the tool's `…/site-packages/` (see table).
   ⚠️ Wiped by `uv tool install --reinstall` — reapply from here if so.
6. Copy the `.sh` + `.py` helpers to `~/` and `chmod +x` the shell scripts.
7. Install the crontab line above.
8. Run `~/run_backfill.sh`; when it exits, confirm with `python ~/query_run.py <a recent date>`.

## Failure visibility
The nightly wrapper calls `check_sync_health.py --write <exit_code>` after every
run, recording `~/garmin_sync_status.json` and appending `~/logs/sync_health.log`.
A broken login (non-zero exit) or a missed night (status >26h old) is then caught
two ways: `check_sync_health.py` (run it anytime for a one-line verdict / non-zero
exit), and the banner `query_run.py` prints on top of every run lookup — so a dead
sync shows up the next time anyone pulls a run. Alerting ignores "no new activity"
(rest days are legitimately quiet); it keys off job-ran-recently + exit-0.

## Notes
- The DB is stored `--no-trackpoints` to stay light, but the downloaded **FIT
  files hold the full per-second stream** — parse those (via `sub7.py` /
  `fitparse`) for second-by-second pace instead of a heavy trackpoint sync.
- GPS over-reads ~1% on roads, ~4% on track — adjust race paces accordingly.
- Never replay the tool's `garmin_session.json` cookies or write to Garmin
  through its browser profile.
