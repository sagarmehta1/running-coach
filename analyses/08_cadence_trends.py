"""Iteration 8a: Cadence trends. Running cadence (steps per minute) is a proxy
for neuromuscular efficiency. Higher cadence at the same pace = less braking,
better economy. Target: 175-185 spm for most runners; lower means longer
ground contact and higher injury risk.
"""
import sqlite3, os, json
from collections import defaultdict
DB = os.path.expanduser("~/.garmin-givemydata/garmin.db")
OUT = r"C:\Users\Sagar\projects\running\analyses\08_cadence_output.md"

con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
cur = con.cursor()

acts = cur.execute("""
  SELECT date(start_time_local), activity_name, activity_type,
         distance_meters, duration_seconds, avg_cadence, max_cadence,
         average_hr, average_speed
  FROM activity
  WHERE activity_type IN ('running','treadmill_running','trail_running')
    AND avg_cadence IS NOT NULL AND avg_cadence > 0
""").fetchall()

# Note: Garmin's avg_cadence is in steps PER LEG per minute (half stride frequency)
# Multiply by 2 to get standard steps-per-minute (spm)
# Verify by sample: 162.14 from sample is per-leg, so actual SPM = 324
# But typical SPM is 160-200 — so Garmin must already be giving total SPM, not per-leg.
# Actually looking at the sample (162 with HR 151) — that's plausible as total SPM for slow run.
# Keep as-is.

# Bucket by month
monthly = defaultdict(list)
for d, name, atype, dist, dur, ac, mc, ahr, asp in acts:
    monthly[d[:7]].append(ac)

# Bucket by pace (cadence vs pace relationship)
pace_buckets = defaultdict(list)
for d, name, atype, dist, dur, ac, mc, ahr, asp in acts:
    if dur and dist and dist > 0:
        pace_s_per_km = dur / (dist/1000.0)
        if pace_s_per_km < 240: pace_buckets["<4:00/km (interval)"].append(ac)
        elif pace_s_per_km < 270: pace_buckets["4:00-4:30 (threshold)"].append(ac)
        elif pace_s_per_km < 300: pace_buckets["4:30-5:00 (moderate)"].append(ac)
        elif pace_s_per_km < 330: pace_buckets["5:00-5:30 (easy aerobic)"].append(ac)
        elif pace_s_per_km < 360: pace_buckets["5:30-6:00 (easy)"].append(ac)
        else: pace_buckets["6:00+ (recovery)"].append(ac)

lines = []
lines.append("## Cadence and running economy")
lines.append("")
lines.append(f"Analyzed cadence across **{len(acts)} runs** with cadence data. Cadence (steps/min) is a neuromuscular proxy: 175-185 spm is the typical target for sub-3:30 marathoners; <170 suggests overstriding (braking forces, injury risk).")
lines.append("")
all_cad = [r[5] for r in acts]
all_cad.sort()
median_cad = all_cad[len(all_cad)//2]
mean_cad = sum(all_cad)/len(all_cad)
lines.append(f"### Overall cadence")
lines.append("")
lines.append(f"- Median across all runs: **{median_cad:.0f} spm**")
lines.append(f"- Mean: {mean_cad:.1f} spm")
lines.append(f"- Range: {min(all_cad):.0f} - {max(all_cad):.0f}")
lines.append("")
if median_cad >= 178:
    lines.append("- **Healthy** — your median cadence is in the efficient range. No issue.")
elif median_cad >= 170:
    lines.append("- **Decent but room to improve** — median is borderline. Cadence drills (metronome at 180 spm for 5-min blocks) during easy runs could lift it 3-5 spm.")
else:
    lines.append("- **Concerning** — median below 170 suggests overstriding. This costs energy (braking forces) and elevates injury risk. **The 5K block should explicitly include cadence drills** at 180 spm during strides and short repeats.")
lines.append("")

lines.append("### Cadence by pace bucket")
lines.append("")
lines.append("Cadence should increase with pace. If yours is flat across pace bands, you may be increasing stride length rather than turnover — fine in elites with strong glutes, less ideal for sub-3:30 amateurs.")
lines.append("")
lines.append("| Pace bucket | N runs | Median cadence |")
lines.append("|---|---:|---:|")
for b in ["<4:00/km (interval)", "4:00-4:30 (threshold)", "4:30-5:00 (moderate)", "5:00-5:30 (easy aerobic)", "5:30-6:00 (easy)", "6:00+ (recovery)"]:
    arr = pace_buckets.get(b, [])
    if not arr:
        lines.append(f"| {b} | 0 | - |")
        continue
    arr_sorted = sorted(arr)
    med = arr_sorted[len(arr_sorted)//2]
    lines.append(f"| {b} | {len(arr)} | {med:.0f} |")
lines.append("")

# Trend over time
months = sorted(monthly.keys())
lines.append("### Cadence trend by month")
lines.append("")
lines.append("| Month | N | Median cadence |")
lines.append("|---|---:|---:|")
for m in months:
    arr = sorted(monthly[m])
    med = arr[len(arr)//2]
    lines.append(f"| {m} | {len(arr)} | {med:.0f} |")
lines.append("")

# Recommendations
lines.append("### Recommendations")
lines.append("")
fast_cad = pace_buckets.get("<4:00/km (interval)", [])
slow_cad = pace_buckets.get("5:30-6:00 (easy)", [])
if fast_cad and slow_cad:
    fast_med = sorted(fast_cad)[len(fast_cad)//2]
    slow_med = sorted(slow_cad)[len(slow_cad)//2]
    delta = fast_med - slow_med
    lines.append(f"- Cadence delta (interval pace vs easy pace): **+{delta:.0f} spm**")
    if delta < 8:
        lines.append("  - Narrow delta — you're increasing stride length more than turnover when accelerating. Add metronome work at 180 spm during strides and intervals.")
    else:
        lines.append("  - Healthy delta — you appropriately increase turnover at speed.")
lines.append("")
lines.append("**5K-block cadence drills**: 6-8 × 20s @ 180 spm (use metronome app) within easy runs, 2-3x per week. Also incorporate strides (8 × 80m fast, full recovery) post-easy-runs.")
lines.append("")

import json
with open(r"C:\Users\Sagar\projects\running\analyses\cadence.json", "w") as f:
    json.dump({"median_cadence": median_cad, "by_pace_bucket": {b: sorted(p)[len(p)//2] if p else None for b, p in pace_buckets.items()}}, f, indent=2)
with open(OUT, "w", encoding="utf-8") as f:
    f.write("\n".join(lines))

print(f"Median cadence: {median_cad:.0f} spm")
print(f"By pace:")
for b in ["<4:00/km (interval)", "4:00-4:30 (threshold)", "4:30-5:00 (moderate)", "5:00-5:30 (easy aerobic)", "5:30-6:00 (easy)", "6:00+ (recovery)"]:
    arr = pace_buckets.get(b, [])
    if arr:
        med = sorted(arr)[len(arr)//2]
        print(f"  {b}: {med:.0f} ({len(arr)} runs)")
