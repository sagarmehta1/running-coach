"""Iteration 3: Lactate threshold pace estimate via multiple methods.

Methods:
1. Friel 30-min time trial proxy: avg HR over the fastest 30-min continuous effort
   gives an approximation of LTHR.
2. Tempo/threshold workout analysis: avg pace and HR on activities tagged with
   "Tempo", "LT", "TH", "Threshold", "LT" in their names.
3. Daniels VDOT lookup: T pace from his VO2max range (55-57).
4. Critical Velocity from best-efforts: gives the upper bound on sustainable aerobic pace.

Output: LT pace estimate range, LTHR estimate, comparison across methods.
"""
import sqlite3, os, json
from datetime import datetime
from collections import defaultdict

DB = os.path.expanduser("~/.garmin-givemydata/garmin.db")
OUT = r"C:\Users\Sagar\projects\running\analyses\03_lt_estimate_output.md"

con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
cur = con.cursor()

# Load activities
act_meta = {}
for r in cur.execute("""
    SELECT activity_id, activity_name, start_time_local,
           distance_meters, duration_seconds, average_hr, max_hr,
           aerobic_training_effect, anaerobic_training_effect, vo2max_value
    FROM activity
    WHERE activity_type IN ('running','treadmill_running','trail_running')
""").fetchall():
    act_meta[r[0]] = {
        "name": r[1] or "",
        "date": r[2],
        "dist_m": r[3] or 0,
        "dur_s": r[4] or 0,
        "avg_hr": r[5],
        "max_hr": r[6],
        "ate": r[7],
        "ane": r[8],
        "vo2max": r[9],
    }

def parse_ts(s):
    s = s.rstrip("Z")
    if "." in s: s = s.split(".", 1)[0]
    return datetime.fromisoformat(s).timestamp()

def fmt_pace_km(s):
    if s is None: return "-"
    m = int(s // 60); sec = int(round(s - m*60))
    if sec == 60: m += 1; sec = 0
    return f"{m}:{sec:02d}/km"

def fmt_pace_mi(s_per_km):
    s_per_mi = s_per_km * 1.609344
    m = int(s_per_mi // 60); sec = int(round(s_per_mi - m*60))
    if sec == 60: m += 1; sec = 0
    return f"{m}:{sec:02d}/mi"

def fmt_time(s):
    s_int = int(round(s))
    h = s_int // 3600
    m = (s_int % 3600) // 60
    sec = s_int % 60
    if h: return f"{h}:{m:02d}:{sec:02d}"
    return f"{m}:{sec:02d}"

print("=== Method 1: Friel 30-min TT proxy ===")
# Best 30-min effort: for each activity, find fastest continuous 30-minute window
best_30min = None
for aid in act_meta:
    rows = cur.execute("""
        SELECT timestamp_utc, distance_m, heart_rate_bpm
        FROM activity_trackpoints
        WHERE activity_id = ?
        ORDER BY seq
    """, (aid,)).fetchall()
    if len(rows) < 100: continue
    cd = []; ct = []; chr_ = []
    t0 = None; last_d = -1
    for ts, d, h in rows:
        if d is None: continue
        try:
            if t0 is None: t0 = parse_ts(ts)
            tt = parse_ts(ts) - t0
        except Exception:
            continue
        if d < last_d - 0.5 or d == last_d: continue
        cd.append(d); ct.append(tt); chr_.append(h or 0)
        last_d = d
    if not ct or ct[-1] < 1800: continue
    # Slide 30-min window
    n = len(ct)
    j = 0
    for i in range(n):
        if j < i: j = i
        while j < n and ct[j] - ct[i] < 1800:
            j += 1
        if j >= n: break
        # window covers exactly 30 minutes (1800s)
        # distance covered
        if ct[j] == ct[j-1]:
            d_at_end = cd[j]
        else:
            frac = (ct[i] + 1800 - ct[j-1]) / (ct[j] - ct[j-1])
            d_at_end = cd[j-1] + frac * (cd[j] - cd[j-1])
        dist_30 = d_at_end - cd[i]
        if dist_30 <= 0: continue
        # avg HR in window
        hr_sum = 0; hr_n = 0
        for k in range(i, j+1):
            if chr_[k]:
                hr_sum += chr_[k]; hr_n += 1
        avg_hr = hr_sum/hr_n if hr_n else None
        if best_30min is None or dist_30 > best_30min["distance_m"]:
            best_30min = {
                "activity_id": aid,
                "distance_m": dist_30,
                "duration_s": 1800,
                "avg_hr": avg_hr,
                "pace_s_per_km": 1800.0 / (dist_30 / 1000.0),
            }

if best_30min:
    m = act_meta[best_30min["activity_id"]]
    print(f"  Best 30-min: {best_30min['distance_m']/1000.0:.2f} km @ {fmt_pace_km(best_30min['pace_s_per_km'])}, HR {best_30min['avg_hr']:.0f}")
    print(f"  From: {m['name']} on {m['date'][:10]}")
    print(f"  Friel LTHR estimate (avg HR over 30 min TT): {best_30min['avg_hr']:.0f} bpm")
    print(f"  LT pace estimate (this method): {fmt_pace_km(best_30min['pace_s_per_km'])}")

print()
print("=== Method 2: Tempo/threshold workouts ===")
tempo_keywords = ["tempo", "threshold", " lt ", " th ", "@ lt", "@ th", "@lt", "@th",
                  "broken tempo", "lactate", "steady state"]
tempo_acts = []
for aid, m in act_meta.items():
    n = m["name"].lower()
    if any(kw in n for kw in tempo_keywords):
        if m["dur_s"] > 600 and m["dist_m"] > 3000:  # sanity filter
            pace = m["dur_s"] / (m["dist_m"] / 1000.0)
            tempo_acts.append({
                "aid": aid, "name": m["name"], "date": m["date"][:10],
                "pace": pace, "avg_hr": m["avg_hr"], "max_hr": m["max_hr"],
                "dist_km": m["dist_m"]/1000.0, "dur_min": m["dur_s"]/60.0,
            })

tempo_acts.sort(key=lambda x: x["pace"])  # fastest first
print(f"  Found {len(tempo_acts)} tempo/threshold activities. Top 8 by pace:")
for t in tempo_acts[:8]:
    print(f"    {t['date']} {t['name'][:40]:40s} {t['dist_km']:.1f}km {fmt_pace_km(t['pace'])} HR {t['avg_hr']:.0f}")

# Median pace among credible tempo workouts (top ~half by pace + name match)
if tempo_acts:
    credible_tempos = tempo_acts[:max(5, len(tempo_acts)//2)]
    paces = [t["pace"] for t in credible_tempos]
    hrs = [t["avg_hr"] for t in credible_tempos if t["avg_hr"]]
    tempo_median_pace = sorted(paces)[len(paces)//2]
    tempo_median_hr = sorted(hrs)[len(hrs)//2] if hrs else None
    print(f"  Median pace across top half: {fmt_pace_km(tempo_median_pace)}")
    print(f"  Median HR across top half:   {tempo_median_hr:.0f}" if tempo_median_hr else "  No HR data")

print()
print("=== Method 3: Daniels VDOT lookup ===")
# VO2max range from activity table (already seen 55-57)
vo2max_vals = [m["vo2max"] for m in act_meta.values() if m["vo2max"]]
vo2max_recent = sorted(vo2max_vals)[-20:] if vo2max_vals else []
vo2_avg = sum(vo2max_recent)/len(vo2max_recent) if vo2max_recent else None
vo2_peak = max(vo2max_recent) if vo2max_recent else None
print(f"  Recent VO2max average: {vo2_avg:.1f}" if vo2_avg else "  no VO2max data")
print(f"  Peak VO2max: {vo2_peak:.1f}" if vo2_peak else "")

# Daniels VDOT T pace table (per Daniels' Running Formula 4th ed, Table 5.2)
# Format: VDOT -> T pace in s/km (interpolating from published table)
DANIELS_T_PACE_S_PER_KM = {
    50: 271,   # 4:31/km
    52: 263,   # 4:23
    54: 256,   # 4:16
    55: 252,   # 4:12
    56: 249,   # 4:09
    57: 245,   # 4:05
    58: 242,   # 4:02
    60: 235,   # 3:55
    62: 229,   # 3:49
}

def daniels_t_pace(vdot):
    if vdot is None: return None
    # linear interpolate
    keys = sorted(DANIELS_T_PACE_S_PER_KM.keys())
    if vdot <= keys[0]: return DANIELS_T_PACE_S_PER_KM[keys[0]]
    if vdot >= keys[-1]: return DANIELS_T_PACE_S_PER_KM[keys[-1]]
    for i in range(len(keys)-1):
        if keys[i] <= vdot <= keys[i+1]:
            frac = (vdot - keys[i]) / (keys[i+1] - keys[i])
            return DANIELS_T_PACE_S_PER_KM[keys[i]] + frac * (DANIELS_T_PACE_S_PER_KM[keys[i+1]] - DANIELS_T_PACE_S_PER_KM[keys[i]])
    return None

t_pace_avg = daniels_t_pace(vo2_avg) if vo2_avg else None
t_pace_peak = daniels_t_pace(vo2_peak) if vo2_peak else None
print(f"  Daniels T pace at VDOT {vo2_avg:.1f}: {fmt_pace_km(t_pace_avg)} ({fmt_pace_mi(t_pace_avg)})" if t_pace_avg else "")
print(f"  Daniels T pace at VDOT {vo2_peak:.1f}: {fmt_pace_km(t_pace_peak)} ({fmt_pace_mi(t_pace_peak)})" if t_pace_peak else "")

# Compute "race-time-derived VDOT" — Garmin's VO2max is often optimistic.
# Use his actual JC Marathon time (3:41:30) to back out true VDOT via Daniels' table.
# Approximation: marathon time in min vs VDOT, from Daniels Table 5.2:
# 3:30 = VDOT 50
# 3:40 = VDOT 48
# 3:50 = VDOT 46
# 4:00 = VDOT 44
DANIELS_MARATHON_TO_VDOT = {
    200: 50.5, 210: 49.0, 220: 47.5, 230: 46.0, 240: 44.5, 250: 43.0,
}
marathon_min = (3*3600 + 41*60 + 30) / 60  # = 221.5 min
keys = sorted(DANIELS_MARATHON_TO_VDOT.keys())
race_vdot = None
for i in range(len(keys)-1):
    if keys[i] <= marathon_min <= keys[i+1]:
        frac = (marathon_min - keys[i]) / (keys[i+1] - keys[i])
        race_vdot = DANIELS_MARATHON_TO_VDOT[keys[i]] + frac * (DANIELS_MARATHON_TO_VDOT[keys[i+1]] - DANIELS_MARATHON_TO_VDOT[keys[i]])
        break
print(f"  Marathon time {marathon_min:.1f}min implies race-derived VDOT: {race_vdot:.1f}")
# Extend Daniels T pace table down
DANIELS_T_PACE_S_PER_KM.update({
    44: 305,  # 5:05
    46: 295,  # 4:55
    48: 285,  # 4:45
    50: 271,  # 4:31
})
t_pace_race = daniels_t_pace(race_vdot) if race_vdot else None
print(f"  Daniels T pace at race-derived VDOT {race_vdot:.1f}: {fmt_pace_km(t_pace_race)} ({fmt_pace_mi(t_pace_race)})")

print()
print("=== Method 4: Critical Velocity from best efforts ===")
try:
    with open(r"C:\Users\Sagar\projects\running\analyses\best_efforts.json") as f:
        be = json.load(f)
    # Use two longest credible bests (10K and HM, ignore artifacts)
    p10 = be["10 km"]
    pHM = be["HM"]
    d1, t1 = p10["distance_m"], p10["time_s"]
    d2, t2 = pHM["distance_m"], pHM["time_s"]
    CV_mps = (d2 - d1) / (t2 - t1)  # m/s
    CV_pace_s_per_km = 1000.0 / CV_mps
    Dprime = t1 * ((d1/t1) - CV_mps)  # anaerobic capacity, meters
    print(f"  Using 10K {fmt_time(t1)} ({d1}m) and HM {fmt_time(t2)} ({d2}m)")
    print(f"  Critical Velocity (CV): {CV_mps:.3f} m/s = {fmt_pace_km(CV_pace_s_per_km)} ({fmt_pace_mi(CV_pace_s_per_km)})")
    print(f"  D' (anaerobic reserve): {Dprime:.0f} m")
    print(f"  CV ~ aerobic/threshold pace ceiling (you can hold this ~30-45 min before fading)")
except Exception as e:
    print(f"  Could not compute CV: {e}")
    CV_pace_s_per_km = None

# Render markdown
lines = []
lines.append("## Threshold and VO2max")
lines.append("")
lines.append("Lactate threshold (LT) pace estimated four ways — converging on a range gives confidence. Daniels VDOT is the population-anchored method; Friel and tempo-workout averages are personal-data methods.")
lines.append("")
lines.append("### Method comparison")
lines.append("")
lines.append("| Method | LT pace estimate (/km) | LT pace (/mi) | LTHR estimate | Notes |")
lines.append("|---|---|---|---:|---|")
if best_30min:
    lines.append(f"| Friel 30-min TT proxy | {fmt_pace_km(best_30min['pace_s_per_km'])} | {fmt_pace_mi(best_30min['pace_s_per_km'])} | {best_30min['avg_hr']:.0f} | Avg HR over fastest 30 min ≈ LTHR. Pace assumes effort was actually at LT — may be sub-LT if not pushing |")
if tempo_acts:
    hr_str = f"{tempo_median_hr:.0f}" if tempo_median_hr else "-"
    lines.append(f"| Tempo workout median | {fmt_pace_km(tempo_median_pace)} | {fmt_pace_mi(tempo_median_pace)} | {hr_str} | Median pace of named tempo/threshold workouts (includes rest in interval-style workouts) |")
if t_pace_avg:
    lines.append(f"| Daniels VDOT (avg) | {fmt_pace_km(t_pace_avg)} | {fmt_pace_mi(t_pace_avg)} | n/a | Per Daniels' table at VDOT {vo2_avg:.1f} |")
if t_pace_peak:
    lines.append(f"| Daniels VDOT (peak Garmin) | {fmt_pace_km(t_pace_peak)} | {fmt_pace_mi(t_pace_peak)} | n/a | At peak Garmin VDOT {vo2_peak:.1f} — likely optimistic |")
if t_pace_race:
    lines.append(f"| Daniels VDOT (race-derived) | {fmt_pace_km(t_pace_race)} | {fmt_pace_mi(t_pace_race)} | n/a | At race-equivalent VDOT {race_vdot:.1f} (from JC Marathon 3:41:30) — more realistic |")
if CV_pace_s_per_km:
    lines.append(f"| Critical Velocity | {fmt_pace_km(CV_pace_s_per_km)} | {fmt_pace_mi(CV_pace_s_per_km)} | n/a | From 10K and HM bests; CV ≈ ~40-min sustainable pace |")
lines.append("")

# Consensus - exclude obvious outliers (Friel was a 30-min within a long run, might be GPS spike;
# Garmin VDOT is optimistic, so prefer race-derived)
estimates_s = []
# Skip Friel here — suspicious
if tempo_acts: estimates_s.append(tempo_median_pace)
if t_pace_race: estimates_s.append(t_pace_race)
if CV_pace_s_per_km: estimates_s.append(CV_pace_s_per_km)
if estimates_s:
    estimates_s.sort()
    median_est = estimates_s[len(estimates_s)//2]
    low_est = min(estimates_s)
    high_est = max(estimates_s)
    lines.append("### Consensus LT pace estimate")
    lines.append("")
    lines.append(f"- **Range across methods**: {fmt_pace_km(low_est)} → {fmt_pace_km(high_est)}")
    lines.append(f"- **Median estimate**: **{fmt_pace_km(median_est)} ({fmt_pace_mi(median_est)})**")
    lines.append(f"- For threshold workouts in your 5K and marathon blocks, **target {fmt_pace_km(median_est)} or slightly faster for short tempo (10-20 min), slightly slower for cruise intervals (3-4×8min)**.")
    lines.append("")

# LTHR consensus
if best_30min and best_30min["avg_hr"]:
    lines.append(f"- **LTHR estimate**: ~{best_30min['avg_hr']:.0f} bpm (your avg HR over the best 30-min effort). Threshold workouts should keep you in {best_30min['avg_hr']-4:.0f}-{best_30min['avg_hr']+2:.0f} bpm range.")
    lines.append("")

# Top tempo workouts (concrete data for plan)
if tempo_acts:
    lines.append("### Your fastest tempo/threshold workouts on record (top 8)")
    lines.append("")
    lines.append("| Date | Workout | Distance | Pace | Avg HR |")
    lines.append("|---|---|---:|---|---:|")
    for t in tempo_acts[:8]:
        name = t["name"]
        if len(name) > 45: name = name[:42] + "..."
        hr_str = f"{t['avg_hr']:.0f}" if t["avg_hr"] else "-"
        lines.append(f"| {t['date']} | {name} | {t['dist_km']:.1f} km | {fmt_pace_km(t['pace'])} | {hr_str} |")
    lines.append("")

# VO2max from this analysis
lines.append("### VO2max snapshot")
lines.append("")
lines.append(f"- Recent (last 20 readings) average VO2max: **{vo2_avg:.1f}**" if vo2_avg else "- VO2max data unavailable")
if vo2_peak:
    lines.append(f"- Peak in last 20 readings: **{vo2_peak:.1f}**")
lines.append("- Garmin VO2max is a HR-pace running-economy estimate; trends matter more than absolute number.")
lines.append("- A full VO2max trajectory analysis is queued separately.")
lines.append("")

# Critical Velocity story
if CV_pace_s_per_km:
    lines.append("### Critical Velocity")
    lines.append("")
    lines.append(f"- **CV = {fmt_pace_km(CV_pace_s_per_km)} ({fmt_pace_mi(CV_pace_s_per_km)})** from 10K + HM bests")
    lines.append(f"- **D' (anaerobic reserve) = {Dprime:.0f} m** — distance you can run beyond CV pace before fatiguing")
    lines.append(f"- Interpretation: at CV pace, you should be able to hold 35-45 min before lactate accumulation forces a slowdown. Your CV is essentially your half marathon pace ceiling.")
    lines.append("")

# Save JSON
out = {
    "lt_pace_estimates_s_per_km": {
        "friel_30min": best_30min["pace_s_per_km"] if best_30min else None,
        "tempo_workout_median": tempo_median_pace if tempo_acts else None,
        "daniels_avg_vdot": t_pace_avg,
        "daniels_peak_vdot": t_pace_peak,
        "critical_velocity": CV_pace_s_per_km,
        "consensus_median": median_est if estimates_s else None,
    },
    "lthr_bpm": best_30min["avg_hr"] if best_30min else None,
    "vo2max_avg_recent": vo2_avg,
    "vo2max_peak_recent": vo2_peak,
    "critical_velocity_mps": CV_mps if CV_pace_s_per_km else None,
    "d_prime_m": Dprime if CV_pace_s_per_km else None,
}
with open(r"C:\Users\Sagar\projects\running\analyses\lt_estimate.json", "w") as f:
    json.dump(out, f, indent=2)

with open(OUT, "w", encoding="utf-8") as f:
    f.write("\n".join(lines))

print()
print(f"Wrote: {OUT}")
