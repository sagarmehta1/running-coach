"""Iteration 7: Hill effect — how elevation gain affects pace at same effort.

Goal: Quantify the pace penalty per 100m of climb. Critical for NYC Marathon planning
because NYC has ~250m total gain (Verrazzano, Pulaski, Queensboro, 5th Ave hills).
"""
import sqlite3, os, json
from collections import defaultdict
DB = os.path.expanduser("~/.garmin-givemydata/garmin.db")
OUT = r"C:\Users\Sagar\projects\running\analyses\07_hill_effect_output.md"

con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
cur = con.cursor()

acts = cur.execute("""
  SELECT activity_id, activity_name, start_time_local,
         distance_meters, duration_seconds, elevation_gain, elevation_loss,
         average_hr, max_hr, max_elevation, min_elevation
  FROM activity
  WHERE activity_type IN ('running','trail_running')
    AND distance_meters > 3000
    AND elevation_gain IS NOT NULL
    AND average_hr IS NOT NULL
""").fetchall()

# Compute pace and elev_per_km
runs = []
for r in acts:
    aid, name, date, dist, dur, eg, el, ahr, mhr, max_e, min_e = r
    pace_s_per_km = dur / (dist/1000.0)
    elev_per_km = eg / (dist/1000.0)  # m of gain per km
    runs.append({
        "aid": aid, "name": name or "", "date": date[:10],
        "dist_km": dist/1000.0, "pace_s_per_km": pace_s_per_km,
        "elev_gain_m": eg, "elev_loss_m": el, "elev_per_km": elev_per_km,
        "avg_hr": ahr,
    })

# Bucket by elev_per_km
buckets = {
    "flat (<5 m/km)": (0, 5),
    "rolling (5-10 m/km)": (5, 10),
    "hilly (10-15 m/km)": (10, 15),
    "very hilly (15-25 m/km)": (15, 25),
    "mountainous (>25 m/km)": (25, 999),
}
by_bucket = defaultdict(list)
for r in runs:
    for b, (lo, hi) in buckets.items():
        if lo <= r["elev_per_km"] < hi:
            by_bucket[b].append(r)
            break

# For each bucket, also subset by HR band (e.g. easy 140-160) to compare apples to apples
def fmt_pace(s):
    m = int(s // 60); sec = int(round(s - m*60))
    if sec == 60: m += 1; sec = 0
    return f"{m}:{sec:02d}"

def fmt_pace_mi(s_per_km):
    s_per_mi = s_per_km * 1.609344
    m = int(s_per_mi // 60); sec = int(round(s_per_mi - m*60))
    if sec == 60: m += 1; sec = 0
    return f"{m}:{sec:02d}"

lines = []
lines.append("## Hill effect on pace")
lines.append("")
lines.append("Quantifies how much elevation gain slows you down per km, controlling for HR band where possible. Critical because NYC Marathon has ~250m of total gain (Verrazzano start, Pulaski Bridge, Queensboro mile 15, 5th Ave miles 22-23).")
lines.append("")

# Bucket summary table
lines.append("### Pace by elevation density (all qualifying activities)")
lines.append("")
lines.append("| Bucket | N runs | Avg pace | Avg pace (mi) | Avg HR | Avg km | Notes |")
lines.append("|---|---:|---|---|---:|---:|---|")
for b in ["flat (<5 m/km)", "rolling (5-10 m/km)", "hilly (10-15 m/km)", "very hilly (15-25 m/km)", "mountainous (>25 m/km)"]:
    arr = by_bucket.get(b, [])
    if not arr:
        lines.append(f"| {b} | 0 | - | - | - | - | _none_ |")
        continue
    paces = [r["pace_s_per_km"] for r in arr]
    hrs = [r["avg_hr"] for r in arr if r["avg_hr"]]
    kms = [r["dist_km"] for r in arr]
    median_p = sorted(paces)[len(paces)//2]
    avg_hr = sum(hrs)/len(hrs) if hrs else 0
    lines.append(f"| {b} | {len(arr)} | {fmt_pace(median_p)}/km | {fmt_pace_mi(median_p)}/mi | {avg_hr:.0f} | {sum(kms)/len(kms):.1f} | |")
lines.append("")

# Control for HR: HR band 145-160 = comfortable aerobic effort
# Compare paces at same HR across elevation buckets
lines.append("### Pace penalty per HR band (controlling for effort)")
lines.append("")
lines.append("Filtering to activities with HR 145-160 (comfortable aerobic effort) so we compare apples to apples.")
lines.append("")
HR_MIN, HR_MAX = 145, 160
lines.append(f"HR band: {HR_MIN}-{HR_MAX}")
lines.append("")
lines.append("| Bucket | N runs | Median pace | Pace vs flat |")
lines.append("|---|---:|---|---|")
flat_median = None
for b in ["flat (<5 m/km)", "rolling (5-10 m/km)", "hilly (10-15 m/km)", "very hilly (15-25 m/km)", "mountainous (>25 m/km)"]:
    arr = [r for r in by_bucket.get(b, []) if r["avg_hr"] and HR_MIN <= r["avg_hr"] <= HR_MAX]
    if not arr:
        lines.append(f"| {b} | 0 | - | - |")
        continue
    paces = [r["pace_s_per_km"] for r in arr]
    median_p = sorted(paces)[len(paces)//2]
    if flat_median is None and "flat" in b:
        flat_median = median_p
        delta = "(baseline)"
    elif flat_median:
        delta_s = median_p - flat_median
        delta = f"{delta_s:+.0f}s/km"
    else:
        delta = ""
    lines.append(f"| {b} | {len(arr)} | {fmt_pace(median_p)}/km | {delta} |")
lines.append("")

# Compute hill penalty in s/km per m of elev/km using linear regression
xs = []
ys = []
for r in runs:
    if r["avg_hr"] and HR_MIN <= r["avg_hr"] <= HR_MAX:
        xs.append(r["elev_per_km"])
        ys.append(r["pace_s_per_km"])
if len(xs) >= 10:
    n = len(xs)
    mean_x = sum(xs)/n; mean_y = sum(ys)/n
    num = sum((xs[i]-mean_x)*(ys[i]-mean_y) for i in range(n))
    den = sum((xs[i]-mean_x)**2 for i in range(n))
    if den > 0:
        slope = num / den
        intercept = mean_y - slope * mean_x
        lines.append(f"### Linear fit (pace s/km vs elev m/km, HR 145-160)")
        lines.append("")
        lines.append(f"- **Pace = {intercept:.1f} + {slope:.2f} × elevation_per_km**")
        lines.append(f"- **Hill penalty: {slope:.2f} seconds/km of pace per additional 1 m/km of climb**")
        lines.append(f"- For a course with 10 m/km of climb, expect ~{slope*10:.0f}s/km slower than flat baseline")
        lines.append("")

# NYC marathon specific: ~250m gain / 42.2km = 5.93 m/km
lines.append("### NYC Marathon projection")
lines.append("")
nyc_elev_per_km = 250.0 / 42.195
if 'slope' in locals():
    nyc_penalty_s_per_km = slope * nyc_elev_per_km
    lines.append(f"- NYC has ~250m total elevation gain over 42.2km = **{nyc_elev_per_km:.1f} m/km**")
    lines.append(f"- Hill-effect penalty at HR-controlled aerobic effort: **{nyc_penalty_s_per_km:+.0f}s/km vs flat baseline**")
    nyc_marathon_extra_s = nyc_penalty_s_per_km * 42.2
    lines.append(f"- Total time penalty for the full marathon: **~{nyc_marathon_extra_s:.0f}s ({nyc_marathon_extra_s/60:.1f} min)** vs a flat marathon at equivalent effort")
    lines.append("")
    lines.append(f"**Implication for the 3:20 goal**: if you can run 3:20 on a FLAT course, NYC's hills add ~{nyc_marathon_extra_s/60:.1f} min, pushing actual finish to ~3:{int(20 + nyc_marathon_extra_s/60):02d}. To finish 3:20 ON NYC, you need flat fitness for about 3:{int(20 - nyc_marathon_extra_s/60):02d} marathon.")
    lines.append("")

# Specific hill workouts done
hill_workouts = [r for r in runs if "hill" in r["name"].lower() or "sprint" in r["name"].lower()]
lines.append("### Your hill-specific workouts")
lines.append("")
if hill_workouts:
    lines.append("| Date | Workout | km | Pace | Elev gain |")
    lines.append("|---|---|---:|---|---:|")
    for w in hill_workouts:
        name = w["name"]
        if len(name) > 50: name = name[:47] + "..."
        lines.append(f"| {w['date']} | {name} | {w['dist_km']:.1f} | {fmt_pace(w['pace_s_per_km'])}/km | {w['elev_gain_m']:.0f}m |")
    lines.append("")
else:
    lines.append("No hill-specific workouts found in the log. **The 5K block should add hill sprints (8-10 x 10-15s) and the marathon block should include strength hill workouts (6-10 x 60-90s).**")
    lines.append("")

# NYC Marathon course preview
lines.append("### NYC course-specific recommendations")
lines.append("")
lines.append("- **Bridges to know**: Verrazzano (mile 0-2, climb then descent), Pulaski (mile 13), Queensboro (mile 15-16, hardest), Madison Ave (mile 19), 5th Ave (miles 22-23, longest sustained climb)")
lines.append("- **Train hills 2x/wk during NYC-specific phase** (Aug-Oct): one hill sprint session (neuromuscular) + one structured hill workout (strength)")
lines.append("- **Long run with hills**: at least 4 of your final 6 long runs should be on hilly routes — Central Park hills or Riverside/FDR routing")
lines.append("- **Don't bank time on Verrazzano descent**: many marathoners blow up later because they hit the descent too hard. Cap effort early; bank glycogen instead.")
lines.append("")

# Save JSON
import json
out = {
    "hill_penalty_s_per_km_per_m_per_km": slope if 'slope' in locals() else None,
    "nyc_total_penalty_seconds": nyc_marathon_extra_s if 'nyc_marathon_extra_s' in locals() else None,
}
with open(r"C:\Users\Sagar\projects\running\analyses\hill_effect.json", "w") as f:
    json.dump(out, f, indent=2, default=str)
with open(OUT, "w", encoding="utf-8") as f:
    f.write("\n".join(lines))

print(f"Hill penalty: {slope:.2f}s/km per m/km of elev" if 'slope' in locals() else "Could not fit linear model")
print(f"NYC extra time: {nyc_marathon_extra_s:.0f}s" if 'nyc_marathon_extra_s' in locals() else "")
print(f"Wrote: {OUT}")
