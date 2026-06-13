"""Iteration 2: Pace-vs-HR aerobic curve from trackpoints.

For each trackpoint with both pace and HR, bucket by HR zone, then compute average
pace per (month, HR bucket). Identify trend: is he running faster at the same HR
over time? That's the cleanest aerobic-fitness signal.

Filters:
- speed_mps > 1.5 (i.e. faster than 11:00/mi — exclude pauses, walking, stopped)
- speed_mps < 5.5 (slower than 4:53/km — exclude GPS spikes / sprints which aren't aerobic-curve material)
- HR in [100, 200]
- Only running activities
"""
import sqlite3, os, json
from collections import defaultdict
from statistics import median, mean, stdev

DB = os.path.expanduser("~/.garmin-givemydata/garmin.db")
OUT = r"C:\Users\Sagar\projects\running\analyses\02_pace_hr_curve_output.md"

con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
cur = con.cursor()

# Activity metadata - only running
act_meta = {}
for r in cur.execute("""
    SELECT activity_id, activity_name, start_time_local
    FROM activity
    WHERE activity_type IN ('running','treadmill_running','trail_running')
""").fetchall():
    act_meta[r[0]] = {"name": r[1] or "", "date": r[2]}

# HR buckets
def hr_bucket(hr):
    if hr < 130: return "Z1 (<130)"
    if hr < 140: return "Z2a (130-139)"
    if hr < 150: return "Z2b (140-149)"
    if hr < 160: return "Z3 (150-159)"
    if hr < 170: return "Z4 (160-169)"
    if hr < 180: return "Z5a (170-179)"
    return "Z5b (180+)"

BUCKET_ORDER = ["Z1 (<130)", "Z2a (130-139)", "Z2b (140-149)", "Z3 (150-159)",
                "Z4 (160-169)", "Z5a (170-179)", "Z5b (180+)"]

# Pull trackpoints in chunks per activity
# Aggregate per-month x bucket: list of (pace_s_per_km) at each tp
month_buckets = defaultdict(lambda: defaultdict(list))   # month -> bucket -> [pace s/km]
all_buckets   = defaultdict(list)                        # bucket -> [pace s/km]

processed_tps = 0
filtered_tps = 0
for aid, meta in act_meta.items():
    month = meta["date"][:7]
    rows = cur.execute("""
        SELECT speed_mps, heart_rate_bpm
        FROM activity_trackpoints
        WHERE activity_id = ?
          AND speed_mps IS NOT NULL AND heart_rate_bpm IS NOT NULL
    """, (aid,)).fetchall()
    for spd, hr in rows:
        if spd is None or hr is None: continue
        processed_tps += 1
        if spd < 1.5 or spd > 5.5:
            continue
        if hr < 100 or hr > 200:
            continue
        pace_s_per_km = 1000.0 / spd
        bucket = hr_bucket(hr)
        month_buckets[month][bucket].append(pace_s_per_km)
        all_buckets[bucket].append(pace_s_per_km)
        filtered_tps += 1

def fmt_pace_km(s):
    if s is None: return "-"
    m = int(s // 60); sec = int(round(s - m*60))
    if sec == 60: m += 1; sec = 0
    return f"{m}:{sec:02d}"

def fmt_pace_mi(s_per_km):
    s_per_mi = s_per_km * 1.609344
    m = int(s_per_mi // 60); sec = int(round(s_per_mi - m*60))
    if sec == 60: m += 1; sec = 0
    return f"{m}:{sec:02d}"

print(f"Trackpoints processed: {processed_tps}, kept after filtering: {filtered_tps}")

# Build markdown
lines = []
lines.append("## Pace-vs-HR profile (the aerobic curve)")
lines.append("")
lines.append(f"Per-trackpoint analysis across all running activities. Filters: speed in [1.5, 5.5] m/s (excludes pauses, walking, sprints), HR in [100, 200] bpm. Total trackpoints used: **{filtered_tps:,}** of {processed_tps:,} (kept {100*filtered_tps/max(processed_tps,1):.0f}%).")
lines.append("")
lines.append("### Overall pace at each HR zone (all 6 months)")
lines.append("")
lines.append("| HR zone | N points | Median pace (/km) | Median pace (/mi) | 10th %ile (faster) | 90th %ile (slower) |")
lines.append("|---|---:|---|---|---|---|")
for b in BUCKET_ORDER:
    paces = sorted(all_buckets[b])
    if not paces: continue
    n = len(paces)
    med = paces[n//2]
    p10 = paces[max(0, int(n*0.10)-1)]
    p90 = paces[min(n-1, int(n*0.90))]
    lines.append(f"| {b} | {n:,} | {fmt_pace_km(med)} | {fmt_pace_mi(med)} | {fmt_pace_km(p10)} | {fmt_pace_km(p90)} |")
lines.append("")

# Per-month progression for each main bucket
lines.append("### Aerobic progression: median pace per month at each HR zone")
lines.append("")
lines.append("Lower (faster) pace at the same HR = improving aerobic fitness. Watch the trend left-to-right.")
lines.append("")
months_sorted = sorted(month_buckets.keys())
header = "| HR zone | " + " | ".join(months_sorted) + " |"
sep    = "|---|" + "---|" * len(months_sorted)
lines.append(header)
lines.append(sep)
for b in BUCKET_ORDER:
    row = [b]
    for m in months_sorted:
        paces = month_buckets[m][b]
        if len(paces) < 30:
            row.append("-")  # insufficient data
        else:
            paces_sorted = sorted(paces)
            med = paces_sorted[len(paces_sorted)//2]
            row.append(fmt_pace_km(med))
    lines.append("| " + " | ".join(row) + " |")
lines.append("")

# Now compute the trend: for each bucket, is pace improving (decreasing)?
lines.append("### Trend in each HR zone (first month vs last month, ≥30 points required)")
lines.append("")
lines.append("| HR zone | Earliest avail (month, med pace) | Latest avail (month, med pace) | Delta /km | Direction |")
lines.append("|---|---|---|---|---|")
for b in BUCKET_ORDER:
    earliest = None
    latest = None
    for m in months_sorted:
        paces = month_buckets[m][b]
        if len(paces) >= 30:
            ps = sorted(paces)
            med = ps[len(ps)//2]
            if earliest is None: earliest = (m, med)
            latest = (m, med)
    if earliest is None or latest is None or earliest[0] == latest[0]:
        lines.append(f"| {b} | _insufficient_ |  |  |  |")
        continue
    delta = latest[1] - earliest[1]
    direction = "FASTER" if delta < -2 else ("SLOWER" if delta > 2 else "flat")
    lines.append(f"| {b} | {earliest[0]} → {fmt_pace_km(earliest[1])}/km | {latest[0]} → {fmt_pace_km(latest[1])}/km | {delta:+.0f}s | {direction} |")
lines.append("")

# Aerobic efficiency score: median pace at HR 150-159 (steady aerobic zone)
z3 = all_buckets["Z3 (150-159)"]
if z3:
    z3s = sorted(z3)
    z3_med = z3s[len(z3s)//2]
    lines.append(f"### Steady aerobic anchor")
    lines.append("")
    lines.append(f"- **Median pace at HR 150-159 (Z3, aerobic steady)**: **{fmt_pace_km(z3_med)}/km ({fmt_pace_mi(z3_med)}/mi)**")
    lines.append(f"- This is your reference effort for easy-to-moderate aerobic running. The pace you can hold here in NYC build is the cleanest fitness checkpoint.")
    lines.append("")

# Compare Z2 vs Z4 spread - large spread = aerobic > anaerobic (endurance-leaning)
z2b = all_buckets["Z2b (140-149)"]
z4 = all_buckets["Z4 (160-169)"]
if z2b and z4:
    z2_med = sorted(z2b)[len(z2b)//2]
    z4_med = sorted(z4)[len(z4)//2]
    spread = z2_med - z4_med  # always positive (Z2 slower than Z4)
    lines.append(f"### Aerobic vs threshold spread")
    lines.append("")
    lines.append(f"- Z2b (140-149) median pace: {fmt_pace_km(z2_med)}/km")
    lines.append(f"- Z4 (160-169) median pace: {fmt_pace_km(z4_med)}/km")
    lines.append(f"- Spread: **{spread:.0f}s/km** (i.e., a 20bpm HR increase from ~145 to ~165 buys you {spread:.0f}s/km of pace)")
    lines.append("")
    if spread > 80:
        lines.append("- A large spread (>80s/km) means you have a strong aerobic-to-threshold ladder — efficient at easy paces, can accelerate when pushed. Healthy sign.")
    elif spread < 50:
        lines.append("- A narrow spread (<50s/km) suggests undertrained threshold/anaerobic systems — you can't accelerate much when HR rises. Speed work would widen the spread.")
    else:
        lines.append("- Moderate spread — typical for an aerobic-base runner with average threshold development.")
    lines.append("")

# Save JSON for predictor use
out_json = {
    "median_pace_per_km_by_hr_zone": {
        b: (sorted(paces)[len(paces)//2] if paces else None) for b, paces in all_buckets.items()
    },
    "points_per_zone": {b: len(p) for b, p in all_buckets.items()},
}
with open(r"C:\Users\Sagar\projects\running\analyses\pace_hr_curve.json", "w") as f:
    json.dump(out_json, f, indent=2)

with open(OUT, "w", encoding="utf-8") as f:
    f.write("\n".join(lines))

print(f"Wrote: {OUT}")
print(f"Trackpoints: {filtered_tps:,} kept")
print()
print("Z3 (150-159) median pace:", fmt_pace_km(sorted(all_buckets["Z3 (150-159)"])[len(all_buckets["Z3 (150-159)"])//2]) if all_buckets["Z3 (150-159)"] else "n/a")
