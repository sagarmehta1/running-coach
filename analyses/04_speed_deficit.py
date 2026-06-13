"""Iteration 4: Speed deficit analysis.

Compare Sagar's actual interval workout paces against:
1. Daniels' R, I, T paces at his race-derived VDOT 47.3 (realistic)
2. Daniels' R, I, T paces at VDOT 50 (next ladder step for 3:30 marathon)
3. Daniels' R, I, T paces at VDOT 54 (3:20 marathon goal)

Identify: what paces he's actually hitting, vs what he'd need to hit for the 3:20 goal.

Approach:
- Find all activities with interval-workout names ("Repeats", "Intervals", "x400", "x800",
  "x1k", "x1M", "Mile Repeats", "8x1 min", etc.)
- For each, extract the splits that represent the WORK reps (fast splits, by HR or distance)
- Compute avg work-rep pace per workout
- Compare to Daniels paces
"""
import sqlite3, os, json, re
from datetime import datetime

DB = os.path.expanduser("~/.garmin-givemydata/garmin.db")
OUT = r"C:\Users\Sagar\projects\running\analyses\04_speed_deficit_output.md"

con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
cur = con.cursor()

# Daniels VDOT pace tables (s/km) - from Daniels' Running Formula 4th ed.
# Approximate values interpolated for our range.
# R = Repetition (200-600m, anaerobic, ~5K-3K race pace and faster)
# I = Interval (800-1600m, VO2max, ~3K-5K race pace)
# T = Threshold (cruise or tempo, ~10K-HM race pace)
# M = Marathon pace
# E = Easy
VDOT_TABLE = {
    # VDOT: (R s/km, I s/km, T s/km, M s/km, E_slow s/km, E_fast s/km)
    44: (243, 257, 305, 343, 410, 365),
    46: (235, 248, 295, 331, 396, 353),
    47: (231, 243, 290, 325, 390, 347),  # interpolated
    48: (227, 239, 285, 319, 384, 341),
    50: (220, 232, 271, 306, 371, 329),
    52: (213, 224, 263, 295, 359, 318),
    54: (206, 217, 256, 285, 348, 308),
    56: (200, 210, 249, 276, 338, 299),
}

def vdot_paces(vdot):
    keys = sorted(VDOT_TABLE.keys())
    if vdot <= keys[0]: return VDOT_TABLE[keys[0]]
    if vdot >= keys[-1]: return VDOT_TABLE[keys[-1]]
    for i in range(len(keys)-1):
        if keys[i] <= vdot <= keys[i+1]:
            frac = (vdot - keys[i]) / (keys[i+1] - keys[i])
            return tuple(VDOT_TABLE[keys[i]][k] + frac * (VDOT_TABLE[keys[i+1]][k] - VDOT_TABLE[keys[i]][k]) for k in range(6))
    return VDOT_TABLE[keys[-1]]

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

# VDOT levels of interest
VDOT_TARGETS = [
    (47.3, "current (race-derived)"),
    (50,   "3:30 marathon level"),
    (52,   "3:25 marathon level"),
    (54,   "3:20 marathon level (NYC goal)"),
]

# Interval workout filter — name patterns
INTERVAL_PATTERNS = [
    "repeat", "interval", "x400", "x800", "x1k", "x1m", "x 800", "x 400",
    "mile repeat", "8x1", "6x1", "4x1", "5x800", "10x800", "6x800", "4x1m", "5x1m",
    "1200m", "800m /", "alternation", "fartlek", "broken tempo", "ladder",
]

# Pull running activities + their splits
interval_acts = []
for r in cur.execute("""
    SELECT activity_id, activity_name, start_time_local,
           distance_meters, duration_seconds, average_hr
    FROM activity
    WHERE activity_type IN ('running','treadmill_running','trail_running')
""").fetchall():
    aid, name, date, dist, dur, ahr = r
    nlow = (name or "").lower()
    if any(p in nlow for p in INTERVAL_PATTERNS) and dur and dur > 600:
        interval_acts.append({
            "aid": aid, "name": name, "date": date,
            "dist_m": dist, "dur_s": dur, "avg_hr": ahr,
        })

print(f"Found {len(interval_acts)} interval workouts")
print()

# For each, pull splits and identify work reps vs rest
# Heuristic: work reps are the FASTER splits within an activity (top half by pace).
# Or, splits where HR > avg HR + some threshold.
for act in interval_acts:
    splits = cur.execute("""
        SELECT split_number, distance_meters, duration_seconds, average_hr, max_hr
        FROM activity_splits
        WHERE activity_id = ?
        ORDER BY split_number
    """, (act["aid"],)).fetchall()
    if not splits: continue
    # Compute pace per split
    sp = []
    for sn, d, du, ahr, mhr in splits:
        if d and du and d > 0 and du > 0:
            sp.append({
                "n": sn, "d": d, "du": du,
                "pace_s_per_km": du / (d/1000.0),
                "ahr": ahr, "mhr": mhr,
            })
    if len(sp) < 2:
        act["work_paces"] = []
        continue
    # Identify "work" splits: faster than median pace by some margin
    # Use median split pace, and call "work" anything > 5% faster than median
    paces = sorted([s["pace_s_per_km"] for s in sp])
    median_pace = paces[len(paces)//2]
    work_splits = [s for s in sp if s["pace_s_per_km"] < median_pace * 0.92]
    # If too few or too many, fall back to top 1/3 fastest
    if len(work_splits) < 2 or len(work_splits) > len(sp) * 0.7:
        n_work = max(2, len(sp) // 3)
        sp_sorted = sorted(sp, key=lambda x: x["pace_s_per_km"])
        work_splits = sp_sorted[:n_work]
    act["work_splits"] = work_splits
    act["all_splits"] = sp
    # Avg work pace (weighted by distance)
    if work_splits:
        total_d = sum(s["d"] for s in work_splits)
        total_t = sum(s["du"] for s in work_splits)
        act["work_pace"] = total_t / (total_d / 1000.0)
        act["work_avg_dist_m"] = total_d / len(work_splits)
        hrs = [s["ahr"] for s in work_splits if s["ahr"]]
        act["work_avg_hr"] = sum(hrs)/len(hrs) if hrs else None
    else:
        act["work_pace"] = None

# Now classify each workout by avg work rep distance (R / I / T territory)
# R: avg rep < 800m
# I: avg rep 800-1600m
# T-ish: avg rep > 1600m or tempo-like
for act in interval_acts:
    if "work_avg_dist_m" not in act or not act.get("work_pace"):
        act["zone"] = None
        continue
    d = act["work_avg_dist_m"]
    if d < 700: act["zone"] = "R (reps, <700m)"
    elif d < 1500: act["zone"] = "I (intervals, 800-1500m)"
    elif d < 2500: act["zone"] = "T/I (large intervals)"
    else: act["zone"] = "T (tempo blocks)"

# Group by zone, compute median work pace
from collections import defaultdict
by_zone = defaultdict(list)
for act in interval_acts:
    if act.get("zone") and act.get("work_pace"):
        by_zone[act["zone"]].append(act)

# Render markdown
lines = []
lines.append("## Speed-specific deficits (the 5K problem)")
lines.append("")
lines.append("Comparing your actual interval workout paces against what Daniels' VDOT tables prescribe for your current fitness (VDOT 47.3, race-derived) and target fitness (VDOT 50/52/54).")
lines.append("")

# Daniels prescription table
lines.append("### Daniels prescribed paces by fitness level")
lines.append("")
lines.append("| VDOT | Marathon equiv | R (reps) | I (intervals) | T (threshold) | M (marathon) | E (easy range) |")
lines.append("|---:|---|---|---|---|---|---|")
for vdot, label in VDOT_TARGETS:
    r, i_, t, m, e_slow, e_fast = vdot_paces(vdot)
    eq_min = {47.3: "3:41", 50: "3:28", 52: "3:21", 54: "3:14"}.get(vdot, "?")
    lines.append(f"| {vdot} ({label}) | {eq_min} | {fmt_pace_km(r)} | {fmt_pace_km(i_)} | {fmt_pace_km(t)} | {fmt_pace_km(m)} | {fmt_pace_km(e_slow)} → {fmt_pace_km(e_fast)} |")
lines.append("")

# Per zone, your actual paces
lines.append("### Your actual interval workout paces (top reps within each workout)")
lines.append("")
for zone_name in ["R (reps, <700m)", "I (intervals, 800-1500m)", "T/I (large intervals)", "T (tempo blocks)"]:
    acts = by_zone.get(zone_name, [])
    if not acts: continue
    lines.append(f"#### {zone_name} — {len(acts)} workouts")
    lines.append("")
    lines.append("| Date | Workout | Avg rep dist | Avg work pace | Avg work HR |")
    lines.append("|---|---|---:|---|---:|")
    acts_sorted = sorted(acts, key=lambda a: a["work_pace"])
    for a in acts_sorted[:10]:
        name = a["name"]
        if len(name) > 45: name = name[:42] + "..."
        hr_str = f"{a['work_avg_hr']:.0f}" if a.get("work_avg_hr") else "-"
        lines.append(f"| {a['date'][:10]} | {name} | {a['work_avg_dist_m']:.0f}m | {fmt_pace_km(a['work_pace'])} | {hr_str} |")
    paces = sorted([a["work_pace"] for a in acts])
    med = paces[len(paces)//2]
    fastest = min(paces)
    lines.append(f"")
    lines.append(f"- **Median work pace in this zone**: {fmt_pace_km(med)}")
    lines.append(f"- **Fastest single workout**: {fmt_pace_km(fastest)}")
    lines.append("")

# Comparison: deficit at each VDOT level
lines.append("### The deficit: your fastest interval pace vs Daniels prescription")
lines.append("")
lines.append("| Zone | Your fastest | Daniels @ VDOT 47.3 | Gap to 47.3 | Daniels @ VDOT 50 | Daniels @ VDOT 54 (3:20 goal) | Gap to 54 |")
lines.append("|---|---|---|---|---|---|---|")
for zone_name, label, idx in [
    ("R (reps, <700m)", "R reps", 0),
    ("I (intervals, 800-1500m)", "I intervals", 1),
    ("T (tempo blocks)", "T tempo", 2),
]:
    acts = by_zone.get(zone_name, [])
    if not acts: continue
    fastest = min(a["work_pace"] for a in acts)
    p47 = vdot_paces(47.3)[idx]
    p50 = vdot_paces(50)[idx]
    p54 = vdot_paces(54)[idx]
    gap_47 = fastest - p47
    gap_54 = fastest - p54
    arrow_47 = ("BEHIND" if gap_47 > 5 else ("ahead" if gap_47 < -5 else "≈"))
    arrow_54 = ("BEHIND" if gap_54 > 5 else ("ahead" if gap_54 < -5 else "≈"))
    lines.append(f"| {label} | {fmt_pace_km(fastest)} | {fmt_pace_km(p47)} | {gap_47:+.0f}s ({arrow_47}) | {fmt_pace_km(p50)} | {fmt_pace_km(p54)} | {gap_54:+.0f}s ({arrow_54}) |")
lines.append("")

# Interpretation
lines.append("### Interpretation")
lines.append("")
lines.append("**Key questions:**")
lines.append("- Is your interval pace ahead of, at, or behind your current VDOT 47.3 prescription? (Are you training above your race fitness?)")
lines.append("- How far is your current interval pace from the 3:20 marathon VDOT 54 prescription? (How much pace progression does the 5K block need to deliver?)")
lines.append("")
lines.append("**The 5K block's job:**")
lines.append("- Train R pace at 3:35-3:40/km (VDOT 47-50 R pace) for ~3 weeks, then accelerate to VDOT 52-54 R pace (3:25-3:30/km) by block end.")
lines.append("- Train I pace at 4:00-4:10/km (VDOT 50-52 I pace) for ~2 weeks, then 3:55-4:00/km by block end.")
lines.append("- These paces are FASTER than you've been running intervals. If you've been doing intervals at 4:30-5:00/km, that's at-or-below your current race fitness — not stimulating improvement.")
lines.append("")
lines.append("**Anchor workouts for 5K block** (paces in min/km; for first 3 weeks use slower end of range):")
lines.append("- **8 × 400m @ 3:30-3:40 (5:38-5:55/mi), 90s jog rest** — VO2 max, alactic")
lines.append("- **6 × 800m @ 3:50-3:55 (6:10-6:18/mi), 2 min rest** — VO2 max")
lines.append("- **5 × 1000m @ 4:00-4:05 (6:26-6:37/mi), 90s jog rest** — VO2 max")
lines.append("- **4 × 1 mile @ 4:05-4:15 (6:34-6:50/mi), 2-3 min jog rest** — threshold-VO2")
lines.append("- **3 km TT in week 4-5 of block as fitness gauge**")
lines.append("")
lines.append("If you can hit 4:00/km for 5 × 1km consistently by end of 5K block, that signals VDOT ~50, predicting a 21:00-22:00 5K race.")
lines.append("")

# Save JSON
import json
out = {
    "vdot_47_paces_s_per_km": {"R": vdot_paces(47.3)[0], "I": vdot_paces(47.3)[1], "T": vdot_paces(47.3)[2], "M": vdot_paces(47.3)[3]},
    "vdot_54_paces_s_per_km": {"R": vdot_paces(54)[0], "I": vdot_paces(54)[1], "T": vdot_paces(54)[2], "M": vdot_paces(54)[3]},
    "actual_zones": {
        zone: {
            "n_workouts": len(acts),
            "median_work_pace_s_per_km": sorted([a["work_pace"] for a in acts])[len(acts)//2],
            "fastest_work_pace_s_per_km": min(a["work_pace"] for a in acts),
        }
        for zone, acts in by_zone.items() if acts
    },
}
with open(r"C:\Users\Sagar\projects\running\analyses\speed_deficit.json", "w") as f:
    json.dump(out, f, indent=2, default=str)

with open(OUT, "w", encoding="utf-8") as f:
    f.write("\n".join(lines))

print(f"Wrote: {OUT}")
print()
print("Summary by zone:")
for zone_name in ["R (reps, <700m)", "I (intervals, 800-1500m)", "T (tempo blocks)"]:
    acts = by_zone.get(zone_name, [])
    if not acts: continue
    paces = sorted([a["work_pace"] for a in acts])
    print(f"  {zone_name}: median {fmt_pace_km(paces[len(paces)//2])}, fastest {fmt_pace_km(paces[0])} ({len(acts)} wkts)")
