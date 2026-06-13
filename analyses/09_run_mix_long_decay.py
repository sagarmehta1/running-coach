"""Iteration 9: Run-type mix (polarized check) + long-run decay.

Part A: Polarized check — % of total time spent in each HR zone.
Part B: Long-run decay — for long runs > 20km, pace by quarter.
"""
import sqlite3, os, json
from collections import defaultdict

DB = os.path.expanduser("~/.garmin-givemydata/garmin.db")
OUT = r"C:\Users\Sagar\projects\running\analyses\09_run_mix_long_decay_output.md"

con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
cur = con.cursor()

# ============================================================
# Part A: Polarized training check
# ============================================================
# Count seconds spent in each HR zone across all trackpoints
zone_seconds = defaultdict(float)
total_s = 0
# We compute seconds-per-trackpoint by averaging adjacent timestamps
# Simplification: assume 1s per trackpoint
# Actually trackpoints could be irregular. Better: use timestamp diffs.

acts = [r[0] for r in cur.execute("""
    SELECT activity_id FROM activity
    WHERE activity_type IN ('running','treadmill_running','trail_running')
""").fetchall()]

from datetime import datetime
def parse_ts(s):
    s = s.rstrip("Z")
    if "." in s: s = s.split(".", 1)[0]
    return datetime.fromisoformat(s).timestamp()

for aid in acts:
    rows = cur.execute("""
        SELECT timestamp_utc, heart_rate_bpm
        FROM activity_trackpoints
        WHERE activity_id = ?
        ORDER BY seq
    """, (aid,)).fetchall()
    if len(rows) < 30: continue
    prev_t = None
    for ts, hr in rows:
        try:
            t = parse_ts(ts)
        except Exception:
            continue
        if hr is None or hr < 80 or hr > 200:
            prev_t = t
            continue
        if prev_t is not None:
            dt = min(t - prev_t, 10)  # cap at 10s to handle pauses
            if dt > 0:
                if hr < 130: z = "Z1 (<130)"
                elif hr < 140: z = "Z2a (130-139)"
                elif hr < 150: z = "Z2b (140-149)"
                elif hr < 160: z = "Z3 (150-159)"
                elif hr < 170: z = "Z4 (160-169)"
                elif hr < 180: z = "Z5a (170-179)"
                else: z = "Z5b (180+)"
                zone_seconds[z] += dt
                total_s += dt
        prev_t = t

print(f"Total running time analyzed: {total_s/3600:.1f} hours")
for z in ["Z1 (<130)", "Z2a (130-139)", "Z2b (140-149)", "Z3 (150-159)", "Z4 (160-169)", "Z5a (170-179)", "Z5b (180+)"]:
    pct = zone_seconds[z] / total_s * 100 if total_s else 0
    print(f"  {z}: {zone_seconds[z]/3600:.1f}h ({pct:.1f}%)")

# Classification:
# Polarized: easy (<140) >= 80%, hard (>=170) ~ 15-20%, middle minimal
# Pyramidal: easy 60-70%, moderate 20-30%, hard 5-10%
# Threshold: moderate-heavy

z1z2 = zone_seconds["Z1 (<130)"] + zone_seconds["Z2a (130-139)"]
z2b = zone_seconds["Z2b (140-149)"]
z3 = zone_seconds["Z3 (150-159)"]
z4 = zone_seconds["Z4 (160-169)"]
z5 = zone_seconds["Z5a (170-179)"] + zone_seconds["Z5b (180+)"]

easy_pct = (z1z2) / total_s * 100
moderate_pct = (z2b + z3) / total_s * 100
threshold_pct = z4 / total_s * 100
hard_pct = z5 / total_s * 100

print()
print(f"Easy (<140):       {easy_pct:.1f}%")
print(f"Moderate (140-160):{moderate_pct:.1f}%")
print(f"Threshold (160-170):{threshold_pct:.1f}%")
print(f"Hard (170+):       {hard_pct:.1f}%")

if easy_pct >= 75 and hard_pct >= 10 and moderate_pct <= 30:
    polarized_label = "Polarized (well-distributed)"
elif easy_pct >= 60 and moderate_pct >= 25:
    polarized_label = "Pyramidal"
elif moderate_pct >= 40:
    polarized_label = "Threshold-heavy / 'junk middle'"
else:
    polarized_label = "Mixed"

# ============================================================
# Part B: Long-run decay
# ============================================================
print()
print("=== Long-run decay analysis ===")
long_runs = cur.execute("""
    SELECT activity_id, activity_name, start_time_local, distance_meters, duration_seconds, average_hr
    FROM activity
    WHERE activity_type IN ('running','treadmill_running','trail_running')
      AND distance_meters >= 20000
    ORDER BY start_time_local
""").fetchall()

long_run_data = []
for aid, name, date, dist, dur, ahr in long_runs:
    # Get trackpoints, compute pace per quarter
    tps = cur.execute("""
        SELECT seq, distance_m, timestamp_utc
        FROM activity_trackpoints WHERE activity_id = ? ORDER BY seq
    """, (aid,)).fetchall()
    if len(tps) < 100: continue
    cd = []; ct = []
    t0 = None; last_d = -1
    for seq, d, ts in tps:
        if d is None: continue
        try:
            if t0 is None: t0 = parse_ts(ts)
            tt = parse_ts(ts) - t0
        except: continue
        if d < last_d - 0.5 or d == last_d: continue
        cd.append(d); ct.append(tt); last_d = d
    if not cd: continue
    total_dist = cd[-1]
    quarters = []
    for q in range(4):
        d_start = total_dist * q/4
        d_end = total_dist * (q+1)/4
        # Find times
        def interp_t_at(d):
            for i in range(len(cd)-1):
                if cd[i] <= d <= cd[i+1]:
                    frac = (d - cd[i]) / (cd[i+1] - cd[i]) if cd[i+1] != cd[i] else 0
                    return ct[i] + frac * (ct[i+1] - ct[i])
            return ct[-1]
        t_start = interp_t_at(d_start)
        t_end = interp_t_at(d_end)
        if t_end > t_start:
            pace = (t_end - t_start) / ((d_end - d_start)/1000.0)
            quarters.append(pace)
    if len(quarters) == 4:
        decay = quarters[3] - quarters[0]  # last vs first quarter
        long_run_data.append({
            "date": date[:10], "name": name or "",
            "dist_km": total_dist/1000.0,
            "quarters": quarters,
            "decay_s_per_km": decay,
        })

def fmt_pace(s):
    m = int(s // 60); sec = int(round(s - m*60))
    if sec == 60: m += 1; sec = 0
    return f"{m}:{sec:02d}"

# ============================================================
# Render markdown
# ============================================================
lines = []
lines.append("## Run-type mix (training intensity distribution)")
lines.append("")
lines.append(f"Per-second HR zone analysis across all running activities. Total time analyzed: **{total_s/3600:.1f} hours**.")
lines.append("")

lines.append("### Time distribution by HR zone")
lines.append("")
lines.append("| HR zone | Time | % of total |")
lines.append("|---|---:|---:|")
for z in ["Z1 (<130)", "Z2a (130-139)", "Z2b (140-149)", "Z3 (150-159)", "Z4 (160-169)", "Z5a (170-179)", "Z5b (180+)"]:
    s = zone_seconds[z]
    pct = s / total_s * 100 if total_s else 0
    lines.append(f"| {z} | {s/3600:.1f} h | {pct:.1f}% |")
lines.append("")

lines.append("### Polarization summary")
lines.append("")
lines.append("| Category | HR range | Your % | Polarized target | Pyramidal target |")
lines.append("|---|---|---:|---:|---:|")
lines.append(f"| Easy | <140 | {easy_pct:.1f}% | 80% | 60-70% |")
lines.append(f"| Moderate ('middle') | 140-160 | {moderate_pct:.1f}% | <10% | 20-30% |")
lines.append(f"| Threshold | 160-170 | {threshold_pct:.1f}% | 5-10% | 5-10% |")
lines.append(f"| Hard (VO2+) | 170+ | {hard_pct:.1f}% | 10-15% | 5-10% |")
lines.append("")
lines.append(f"**Classification: {polarized_label}**")
lines.append("")

# Interpretation
if moderate_pct > 50:
    lines.append("**Diagnosis: classic 'junk middle' training pattern.** Way too much time at moderate effort (Z2b + Z3), not enough true easy OR true hard. This is the most common amateur runner mistake. It produces moderate fitness gains but doesn't drive aerobic OR VO2 adaptations efficiently.")
    lines.append("")
    lines.append("**Fix in 5K block**: enforce strict easy/hard binary. Easy days at HR <140 (this WILL feel painfully slow at first — that's the point). Hard days at HR 170+. Skip the comfortable middle entirely.")
elif easy_pct >= 70 and hard_pct >= 10:
    lines.append("**Diagnosis: reasonably polarized.** Your distribution is closer to what research suggests is optimal. Build on this in the 5K block.")
else:
    lines.append("**Diagnosis: pyramidal/mixed.** Not bad but not optimal. Consider tilting more polarized for the 5K block — more truly easy, more truly hard, less middle.")
lines.append("")

# Long-run decay
lines.append("## Long-run pace decay")
lines.append("")
lines.append(f"For long runs >= 20km ({len(long_run_data)} qualifying runs), pace per quarter. Positive decay = fade; negative = negative split (acceleration).")
lines.append("")
lines.append("| Date | Run | Total km | Q1 | Q2 | Q3 | Q4 | Decay Q4-Q1 |")
lines.append("|---|---|---:|---|---|---|---|---|")
for r in long_run_data:
    name = r["name"]
    if len(name) > 35: name = name[:32] + "..."
    qs = r["quarters"]
    decay_str = f"{r['decay_s_per_km']:+.0f}s/km"
    lines.append(f"| {r['date']} | {name} | {r['dist_km']:.1f} | {fmt_pace(qs[0])} | {fmt_pace(qs[1])} | {fmt_pace(qs[2])} | {fmt_pace(qs[3])} | {decay_str} |")
lines.append("")

# Decay summary
if long_run_data:
    decays = sorted([r["decay_s_per_km"] for r in long_run_data])
    median_decay = decays[len(decays)//2]
    n_positive_split = sum(1 for d in decays if d > 10)
    n_even = sum(1 for d in decays if -10 <= d <= 10)
    n_negative = sum(1 for d in decays if d < -10)
    lines.append(f"### Long-run pacing pattern")
    lines.append("")
    lines.append(f"- **Median decay**: {median_decay:+.0f}s/km from Q1 to Q4")
    lines.append(f"- **Positive splits (fading)**: {n_positive_split} runs")
    lines.append(f"- **Even pace** (±10s): {n_even} runs")
    lines.append(f"- **Negative splits** (accelerating): {n_negative} runs")
    lines.append("")
    if median_decay > 20:
        lines.append("**You fade in long runs.** Median Q4 is 20s+/km slower than Q1. This pattern carries into races — marathon positive splits are a common consequence. **Practice: aim for even or negative-split long runs in the marathon block.** Run Q1 deliberately slow to bank glycogen.")
    elif median_decay < -10:
        lines.append("**You negative-split consistently — excellent.** Your long-run discipline is good; carry this into race day.")
    else:
        lines.append("**Even pacing across quarters — good.** Your long-run execution is solid. Maintain this discipline.")
    lines.append("")

# Save JSON
import json
out = {
    "zone_pct": {z: zone_seconds[z]/total_s*100 if total_s else 0 for z in zone_seconds},
    "polarization": polarized_label,
    "long_run_decay_median": median_decay if long_run_data else None,
    "n_long_runs": len(long_run_data),
}
with open(r"C:\Users\Sagar\projects\running\analyses\run_mix_decay.json", "w") as f:
    json.dump(out, f, indent=2, default=str)

with open(OUT, "w", encoding="utf-8") as f:
    f.write("\n".join(lines))

print(f"Wrote: {OUT}")
print(f"Polarization: {polarized_label}")
print(f"Long-run decay median: {median_decay if long_run_data else 'n/a'}")
