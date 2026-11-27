#!/usr/bin/env python3
"""Fast read-only lookup of a run from the box Garmin mirror.

Usage:
    query_run.py                 # today's running activities
    query_run.py 2026-11-26      # that date's running activities
    query_run.py 25205195975     # a specific activity by id

Prints a summary line + per-mile splits. Read-only; no network, no login.
"""
import sqlite3, os, sys, json, datetime

DB = os.path.expanduser("~/.garmin-givemydata/garmin.db")
STATUS = os.path.expanduser("~/garmin_sync_status.json")


def health_banner():
    """One-line sync-health line so a stale/broken nightly sync is visible."""
    try:
        with open(STATUS) as f:
            s = json.load(f)
        last = datetime.datetime.fromisoformat(s["last_run"])
        age_h = (datetime.datetime.now().astimezone() - last).total_seconds() / 3600
        if s.get("exit_code", 1) != 0:
            print(f"[X] SYNC HEALTH: last sync FAILED (exit {s.get('exit_code')}, {s['last_run']})")
        elif age_h > 26:
            print(f"[!] SYNC HEALTH: stale - last OK sync {age_h:.0f}h ago ({s['last_run']})")
        else:
            print(f"[ok] sync {age_h:.0f}h ago")
    except FileNotFoundError:
        pass
    except Exception:
        pass


def dur(s):
    if not s:
        return "-"
    s = float(s)
    m = int(s // 60)
    sec = int(round(s - 60 * m))
    if sec == 60:
        m += 1
        sec = 0
    return f"{m}:{sec:02d}"


def pace(sec, meters):
    if not sec or not meters:
        return "-"
    spm = sec / (meters / 1609.344)
    mm = int(spm // 60)
    ss = int(round(spm - 60 * mm))
    if ss == 60:
        mm += 1
        ss = 0
    return f"{mm}:{ss:02d}"


def main():
    health_banner()
    arg = sys.argv[1] if len(sys.argv) > 1 else datetime.date.today().isoformat()
    c = sqlite3.connect(DB)

    if arg.isdigit() and len(arg) > 6:
        where, params = "activity_id = ?", (int(arg),)
    else:
        nxt = (datetime.date.fromisoformat(arg) + datetime.timedelta(days=1)).isoformat()
        where = ("start_time_local >= ? AND start_time_local < ? "
                 "AND activity_type LIKE '%running%'")
        params = (arg + " 00:00", nxt + " 00:00")

    rows = c.execute(f"""SELECT activity_id,activity_name,activity_type,start_time_local,
        distance_meters,duration_seconds,average_hr,max_hr,elevation_gain,elevation_loss
        FROM activity WHERE {where} ORDER BY start_time_local""", params).fetchall()

    if not rows:
        print(f"No running activities for {arg}")
        return

    for (aid, name, typ, st, dist, ds, ahr, mhr, eg, el) in rows:
        mi = (dist or 0) / 1609.344
        print(f"\n{st}  {name}  [{typ}]  id={aid}")
        print(f"  {mi:.2f} mi   {dur(ds)}   {pace(ds, dist)}/mi   "
              f"HR {int(ahr) if ahr else '-'}/{int(mhr) if mhr else '-'}   "
              f"elev +{(eg or 0) * 3.281:.0f}/-{(el or 0) * 3.281:.0f} ft")
        sp = c.execute("""SELECT split_number,distance_meters,duration_seconds,
            average_hr,max_hr,elevation_gain,elevation_loss
            FROM activity_splits WHERE activity_id=? ORDER BY split_number""", (aid,)).fetchall()
        if sp:
            print(f"  {'mi':>3}  {'dist':>5}  {'time':>6}  {'pace':>8}  {'HR':>7}  elev ft")
            for (sn, d, t, a, mx, g, l) in sp:
                print(f"  {sn:>3}  {(d or 0) / 1609.344:5.2f}  {dur(t):>6}  {pace(t, d):>6}/mi  "
                      f"{(int(a) if a else '-')}/{(int(mx) if mx else '-'):<3}  "
                      f"+{(g or 0) * 3.281:.0f}/-{(l or 0) * 3.281:.0f}")


if __name__ == "__main__":
    main()
