"""Iteration 1 (revised): true best efforts from trackpoints.

Approach:
- For each running activity with trackpoint data, build sorted lists of (cum_dist, timestamp).
- For each target distance D, slide a two-pointer window: find the smallest time delta
  for any window where distance delta >= D. Linearly interpolate at the boundaries to
  hit exactly D meters.
- This gives true continuous best efforts (no mixing of work + rest from interval workouts).
- Filter: only count activities with real GPS distance (i.e., last trackpoint distance > 0).
"""
import sqlite3, os, json
from collections import defaultdict
from datetime import datetime

DB = os.path.expanduser("~/.garmin-givemydata/garmin.db")
OUT = r"C:\Users\Sagar\projects\running\analyses\01_best_efforts_output.md"
JSON_OUT = r"C:\Users\Sagar\projects\running\analyses\best_efforts.json"

con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
cur = con.cursor()

# Activity metadata
activities = {}
for r in cur.execute("""
    SELECT activity_id, activity_name, activity_type, start_time_local
    FROM activity
    WHERE activity_type IN ('running','treadmill_running','trail_running')
""").fetchall():
    activities[r[0]] = {"name": r[1] or "", "type": r[2], "date": r[3]}

# Targets in meters (added 400m, 800m, 3K for completeness)
TARGETS = [
    ("400m",     400.0),
    ("800m",     800.0),
    ("1 km",     1000.0),
    ("1 mile",   1609.34),
    ("3 km",     3000.0),
    ("5 km",     5000.0),
    ("10 km",    10000.0),
    ("HM",       21097.5),
    ("Marathon", 42195.0),
]

best = {name: None for name, _ in TARGETS}

def parse_ts(s):
    # 2026-05-22T21:42:10  or  ...:10.123  or  ...Z
    s = s.rstrip("Z")
    if "." in s:
        try:
            return datetime.fromisoformat(s).timestamp()
        except Exception:
            # truncate fractional
            s = s.split(".", 1)[0]
    return datetime.fromisoformat(s).timestamp()

# Pull trackpoints activity by activity
act_ids = list(activities.keys())
processed = 0
for aid in act_ids:
    rows = cur.execute("""
        SELECT seq, timestamp_utc, distance_m, heart_rate_bpm
        FROM activity_trackpoints
        WHERE activity_id = ?
        ORDER BY seq
    """, (aid,)).fetchall()
    if len(rows) < 50:
        continue
    # Build cum arrays - filter to only points where distance is monotonic increasing
    cd = []  # cumulative distance (meters)
    ct = []  # cumulative time (seconds since start)
    hr = []  # HR at each point
    t0 = None
    last_d = -1.0
    for seq, ts, d, h in rows:
        if d is None: continue
        if t0 is None:
            try:
                t0 = parse_ts(ts)
            except Exception:
                t0 = None
                continue
        try:
            tt = parse_ts(ts) - t0
        except Exception:
            continue
        if d < last_d - 0.5: continue  # skip backwards jumps (sensor glitches)
        if d == last_d: continue
        cd.append(d)
        ct.append(tt)
        hr.append(h if h else 0)
        last_d = d

    if len(cd) < 50 or cd[-1] < 400:
        continue
    processed += 1

    # Two-pointer sliding window per target
    n = len(cd)
    for tname, target_m in TARGETS:
        if cd[-1] < target_m:
            continue
        j = 0
        for i in range(n):
            if j < i: j = i
            # advance j until cd[j] - cd[i] >= target_m
            while j < n and cd[j] - cd[i] < target_m:
                j += 1
            if j >= n: break
            # window [i, j], with cd[j] - cd[i] >= target_m
            # interpolate at j boundary: between cd[j-1] and cd[j], find t at exactly cd[i]+target_m
            d_at_end = cd[i] + target_m
            if j == 0: continue
            # cd[j-1] < d_at_end <= cd[j]
            if cd[j] == cd[j-1]:
                t_at_end = ct[j]
            else:
                frac = (d_at_end - cd[j-1]) / (cd[j] - cd[j-1])
                t_at_end = ct[j-1] + frac * (ct[j] - ct[j-1])
            window_s = t_at_end - ct[i]
            if window_s <= 0:
                continue
            # average HR in window (approximate using points within window)
            hr_sum = 0; hr_cnt = 0
            for k in range(i, j+1):
                if hr[k]:
                    hr_sum += hr[k]; hr_cnt += 1
            avg_hr = hr_sum / hr_cnt if hr_cnt else None
            cur_best = best[tname]
            if cur_best is None or window_s < cur_best["time_s"]:
                best[tname] = {
                    "time_s": window_s,
                    "activity_id": aid,
                    "avg_hr": avg_hr,
                    "start_d_in_run": cd[i],
                }

print(f"Processed {processed} activities with usable trackpoints.")
print()

def fmt_time(s):
    s_int = int(round(s))
    h = s_int // 3600
    m = (s_int % 3600) // 60
    sec = s_int % 60
    if h: return f"{h}:{m:02d}:{sec:02d}"
    if m: return f"{m}:{sec:02d}"
    return f"{s:.1f}s"

def fmt_pace_mi(s_per_m):
    p = s_per_m * 1609.34
    m = int(p // 60); sec = int(round(p - m*60))
    if sec == 60: m += 1; sec = 0
    return f"{m}:{sec:02d}/mi"

def fmt_pace_km(s_per_m):
    p = s_per_m * 1000
    m = int(p // 60); sec = int(round(p - m*60))
    if sec == 60: m += 1; sec = 0
    return f"{m}:{sec:02d}/km"

# Save JSON
out_json = {}
for tname, target_m in TARGETS:
    b = best[tname]
    if b is None: continue
    out_json[tname] = {
        "time_s": b["time_s"],
        "distance_m": target_m,
        "avg_hr": b["avg_hr"],
        "activity_id": b["activity_id"],
        "activity_date": activities[b["activity_id"]]["date"],
        "activity_name": activities[b["activity_id"]]["name"],
    }
with open(JSON_OUT, "w") as f:
    json.dump(out_json, f, indent=2, default=str)

# Render markdown
lines = []
lines.append("## Best efforts (from trackpoints — true continuous bests)")
lines.append("")
lines.append(f"Computed across {processed} activities with usable GPS trackpoint data (true rolling-window analysis; sub-second interpolation at window boundaries). For each target distance D, the script finds the fastest continuous segment of exactly D meters across all your runs. Unlike split-based methods, this correctly excludes interval-workout rest periods.")
lines.append("")
lines.append("| Target | Best time | Pace | Avg HR | Activity | Date | At km into run |")
lines.append("|---|---|---|---:|---|---|---:|")
for tname, target_m in TARGETS:
    b = best[tname]
    if b is None:
        lines.append(f"| {tname} | _no qualifying activity_ |  |  |  |  |  |")
        continue
    act = activities[b["activity_id"]]
    aname = (act["name"] or "(unnamed)")
    if len(aname) > 36: aname = aname[:33] + "..."
    pace_s_per_m = b["time_s"] / target_m
    hr_str = str(int(b["avg_hr"])) if b["avg_hr"] else "-"
    lines.append(f"| {tname} | {fmt_time(b['time_s'])} | {fmt_pace_mi(pace_s_per_m)} ({fmt_pace_km(pace_s_per_m)}) | {hr_str} | {aname} | {act['date'][:10]} | {b['start_d_in_run']/1000:.1f} |")
lines.append("")

# Comparison to stated PRs
lines.append("### Comparison to stated race PRs")
lines.append("")
m5k = best.get("5 km")
mfull = best.get("Marathon")
if m5k:
    pr_5k_s = 24.5 * 60
    diff = pr_5k_s - m5k["time_s"]
    pct = (diff / pr_5k_s) * 100
    lines.append(f"- **5K PR**: 24:30 stated. Training best: {fmt_time(m5k['time_s'])} ({diff:+.0f}s, {pct:+.1f}%).")
if mfull:
    pr_m_s = 3*3600 + 41*60 + 30
    diff = pr_m_s - mfull["time_s"]
    pct = (diff / pr_m_s) * 100
    lines.append(f"- **Marathon PR (Jersey City)**: 3:41:30 stated. Training best: {fmt_time(mfull['time_s'])} ({diff:+.0f}s, {pct:+.1f}%).")
lines.append("")
lines.append("If training best is significantly faster than race PR, the PR is likely a soft mark — either an aggressive training day, a fast workout segment, or a sustained tempo. If training best is slower than race PR, the race PR was a peak day not replicated in training.")
lines.append("")

with open(OUT, "w", encoding="utf-8") as f:
    f.write("\n".join(lines))

print(f"Wrote: {OUT}")
print(f"Wrote: {JSON_OUT}")
print()
for tname, _ in TARGETS:
    b = best[tname]
    if b is None:
        print(f"  {tname}: no data")
    else:
        target_m = dict(TARGETS)[tname]
        pace = b["time_s"] / target_m
        print(f"  {tname}: {fmt_time(b['time_s'])} @ {fmt_pace_mi(pace)} (HR {int(b['avg_hr']) if b['avg_hr'] else '-'}) on {activities[b['activity_id']]['date'][:10]}")
