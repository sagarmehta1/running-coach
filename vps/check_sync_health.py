#!/usr/bin/env python3
"""Garmin sync health: record a run's result, or report current health.

    check_sync_health.py --write <exit_code>   # called by garmin_sync.sh
    check_sync_health.py                        # print verdict; exit 1 if unhealthy

Healthy = the last nightly run happened within STALE_HOURS and exited 0.
Newest-activity date is shown for info but NOT used to alert — rest days make
"no new activity" ambiguous, so alerting on it would cry wolf.
"""
import sqlite3, os, sys, json, datetime

DB = os.path.expanduser("~/.garmin-givemydata/garmin.db")
STATUS = os.path.expanduser("~/garmin_sync_status.json")
HEALTH_LOG = os.path.expanduser("~/logs/sync_health.log")
STALE_HOURS = 26  # nightly cadence is 24h; a little slack


def newest_dates():
    c = sqlite3.connect(DB)
    a = c.execute("SELECT MAX(start_time_local) FROM activity").fetchone()[0]
    r = c.execute("SELECT MAX(start_time_local) FROM activity "
                  "WHERE activity_type IN ('running','treadmill_running','track_running')"
                  ).fetchone()[0]
    return (a or "")[:10], (r or "")[:10]


def do_write(rc):
    now = datetime.datetime.now().astimezone()
    newest_act, newest_run = newest_dates()
    result = "OK" if rc == 0 else "FAIL"
    status = {
        "last_run": now.isoformat(timespec="seconds"),
        "exit_code": rc,
        "result": result,
        "newest_activity": newest_act,
        "newest_running": newest_run,
    }
    tmp = STATUS + ".tmp"
    with open(tmp, "w") as f:
        json.dump(status, f, indent=2)
    os.replace(tmp, STATUS)
    with open(HEALTH_LOG, "a") as f:
        f.write(f"{now.isoformat(timespec='seconds')}  {result}  exit={rc}  "
                f"newest_run={newest_run}\n")
    print(f"[health] wrote {result} (exit={rc}, newest_run={newest_run})")


def do_check():
    if not os.path.exists(STATUS):
        print("FAIL: no sync status file — the nightly sync may have never run")
        return 1
    with open(STATUS) as f:
        s = json.load(f)
    last = datetime.datetime.fromisoformat(s["last_run"])
    age_h = (datetime.datetime.now().astimezone() - last).total_seconds() / 3600
    problems = []
    if s.get("exit_code", 1) != 0:
        problems.append(f"last sync FAILED (exit {s.get('exit_code')})")
    if age_h > STALE_HOURS:
        problems.append(f"no sync in {age_h:.0f}h (last run {s['last_run']})")
    newest_run = s.get("newest_running", "?")
    if problems:
        print("[X] GARMIN SYNC UNHEALTHY: " + "; ".join(problems))
        print(f"    newest running activity in DB: {newest_run}")
        return 1
    print(f"[ok] sync healthy - last run {s['last_run']} (exit 0, {age_h:.0f}h ago); "
          f"newest run {newest_run}")
    return 0


def main():
    if len(sys.argv) >= 3 and sys.argv[1] == "--write":
        do_write(int(sys.argv[2]))
        return 0
    return do_check()


if __name__ == "__main__":
    sys.exit(main())
