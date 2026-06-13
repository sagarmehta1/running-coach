"""Iteration 10: Training load analysis.

Approach:
- For each day, compute acute (7-day) and chronic (28-day) training stress
- Use distance * intensity_factor as a proxy if training_load isn't populated
- ACWR (acute:chronic workload ratio) should be 0.8-1.3 for healthy ramp
- Identify weeks of high ramp (>1.3) and low (<0.7)
- Match against the coach's intended ramp pattern
"""
import sqlite3, os, json
from datetime import date, timedelta
from collections import defaultdict

DB = os.path.expanduser("~/.garmin-givemydata/garmin.db")
OUT = r"C:\Users\Sagar\projects\running\analyses\10_training_load_output.md"

con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
cur = con.cursor()

acts = cur.execute("""
    SELECT date(start_time_local), activity_name, distance_meters, duration_seconds,
           average_hr, max_hr, training_load, aerobic_training_effect, anaerobic_training_effect
    FROM activity
    WHERE activity_type IN ('running','treadmill_running','trail_running')
    ORDER BY start_time_local
""").fetchall()

# Build per-day load
per_day_load = defaultdict(float)
per_day_km = defaultdict(float)
per_day_runs = defaultdict(int)

for d, name, dist, dur, ahr, mhr, tl, ate, ane in acts:
    if not d or not dist or not dur: continue
    km = dist / 1000.0
    per_day_km[d] += km
    per_day_runs[d] += 1
    # Use training_load if available
    if tl is not None:
        per_day_load[d] += tl
    else:
        # Proxy: km × intensity factor
        # Intensity ≈ avg_hr / max_hr (if max_hr present) or 0.7 default
        intensity = 0.7
        if ahr and mhr and mhr > 0:
            intensity = ahr / mhr
        elif ate:
            intensity = 0.5 + 0.15 * ate
        # TRIMP-like score: km × intensity²
        load = km * (intensity ** 2) * 100  # arbitrary scale
        per_day_load[d] += load

# Build daily series
start_date = date.fromisoformat("2025-11-22")
end_date = date.fromisoformat("2026-05-22")
days = []
d = start_date
while d <= end_date:
    days.append(d.isoformat())
    d += timedelta(days=1)

# Rolling sums
acute_7d = []
chronic_28d = []
acwr = []
weekly_km = []
for i, day in enumerate(days):
    a7 = sum(per_day_load[days[j]] for j in range(max(0, i-6), i+1))
    c28 = sum(per_day_load[days[j]] for j in range(max(0, i-27), i+1))
    w7_km = sum(per_day_km[days[j]] for j in range(max(0, i-6), i+1))
    acute_7d.append(a7)
    chronic_28d.append(c28)
    weekly_km.append(w7_km)
    avg_chronic = c28/4 if c28 > 0 else 0
    acwr.append(a7 / avg_chronic if avg_chronic > 0 else 0)

# Per-week summary (Mondays)
weekly_data = []
for i, day in enumerate(days):
    d_obj = date.fromisoformat(day)
    if d_obj.weekday() == 0:  # Monday
        weekly_data.append({
            "week": day,
            "km": weekly_km[i+6] if i+6 < len(days) else weekly_km[-1],  # Sunday end of week
            "acwr": acwr[i+6] if i+6 < len(days) else acwr[-1],
        })

print(f"Total weekly km data points: {len(weekly_data)}")
print()

# Identify high-ramp weeks and low-ramp weeks
high_ramp = [w for w in weekly_data if w["acwr"] > 1.3]
low_ramp = [w for w in weekly_data if w["acwr"] < 0.7 and w["acwr"] > 0]

print(f"High ramp weeks (ACWR>1.3): {len(high_ramp)}")
for w in high_ramp[:5]:
    print(f"  {w['week']}: km={w['km']:.1f}, ACWR={w['acwr']:.2f}")
print(f"Low ramp/recovery weeks (ACWR<0.7): {len(low_ramp)}")
for w in low_ramp[:5]:
    print(f"  {w['week']}: km={w['km']:.1f}, ACWR={w['acwr']:.2f}")

# Render markdown
lines = []
lines.append("## Training load patterns")
lines.append("")
lines.append("Acute (7-day) vs chronic (28-day) workload ratio (ACWR). Healthy range: 0.8-1.3. Above 1.5 = injury risk spike. Below 0.7 = detraining.")
lines.append("")

# Per-week table
lines.append("### Weekly load progression")
lines.append("")
lines.append("| Week start | Weekly km | ACWR | Status |")
lines.append("|---|---:|---:|---|")
for w in weekly_data:
    status = "high ramp" if w["acwr"] > 1.3 else ("recovery" if w["acwr"] < 0.7 else "build" if w["acwr"] > 1.05 else "maintain")
    lines.append(f"| {w['week']} | {w['km']:.1f} | {w['acwr']:.2f} | {status} |")
lines.append("")

# Summary stats
acwrs_clean = [w["acwr"] for w in weekly_data if w["acwr"] > 0]
if acwrs_clean:
    avg_acwr = sum(acwrs_clean) / len(acwrs_clean)
    max_acwr = max(acwrs_clean)
    pct_in_sweet_spot = 100 * sum(1 for x in acwrs_clean if 0.8 <= x <= 1.3) / len(acwrs_clean)
    pct_risky = 100 * sum(1 for x in acwrs_clean if x > 1.5) / len(acwrs_clean)

    lines.append("### Load discipline assessment")
    lines.append("")
    lines.append(f"- **Avg ACWR over cycle**: {avg_acwr:.2f}")
    lines.append(f"- **Peak ACWR**: {max_acwr:.2f}")
    lines.append(f"- **% of weeks in healthy zone (0.8-1.3)**: {pct_in_sweet_spot:.0f}%")
    lines.append(f"- **% of weeks in risky zone (>1.5)**: {pct_risky:.0f}%")
    lines.append(f"- High-ramp weeks (ACWR > 1.3): {len(high_ramp)}")
    lines.append(f"- Recovery weeks (ACWR < 0.7): {len(low_ramp)}")
    lines.append("")
    if pct_in_sweet_spot > 70:
        lines.append("**Discipline rating: GOOD.** Most weeks in the healthy ramp zone. Coach managed your build well.")
    elif pct_risky > 20:
        lines.append("**Discipline rating: ATTENTION.** Substantial time in high-injury-risk zone. The NYC plan should smooth ramps more carefully.")
    else:
        lines.append("**Discipline rating: ADEQUATE.** Some variance but generally controlled.")
    lines.append("")

# Recovery week cadence
lines.append("### Recovery week cadence")
lines.append("")
# Find weeks where km dropped >20% from prior week
drops = []
for i in range(1, len(weekly_data)):
    prev = weekly_data[i-1]["km"]
    cur = weekly_data[i]["km"]
    if prev > 0 and cur < prev * 0.8:
        drops.append({"week": weekly_data[i]["week"], "prev_km": prev, "cur_km": cur, "pct_drop": (1 - cur/prev) * 100})
lines.append(f"Recovery weeks identified (>=20% km drop from prior): {len(drops)}")
lines.append("")
if drops:
    lines.append("| Week | Prior week km | Recovery week km | Drop |")
    lines.append("|---|---:|---:|---:|")
    for d in drops:
        lines.append(f"| {d['week']} | {d['prev_km']:.1f} | {d['cur_km']:.1f} | -{d['pct_drop']:.0f}% |")
    lines.append("")
    # Cadence: average gap between recovery weeks
    if len(drops) >= 2:
        gaps = []
        for i in range(1, len(drops)):
            d1 = date.fromisoformat(drops[i-1]["week"])
            d2 = date.fromisoformat(drops[i]["week"])
            gaps.append((d2-d1).days // 7)
        avg_gap = sum(gaps) / len(gaps)
        lines.append(f"- **Avg gap between recovery weeks: {avg_gap:.1f} weeks**")
        if 2.5 <= avg_gap <= 4.5:
            lines.append("  - Classic 3-up-1-down cycle. Good marathon block discipline.")
        elif avg_gap > 5:
            lines.append("  - Recovery weeks too spaced — may accumulate fatigue. NYC plan should enforce strict 3-up-1-down.")
        else:
            lines.append("  - Recovery too frequent — may dilute training adaptations.")
    lines.append("")

# Implications for NYC plan
lines.append("### Implications for NYC plan")
lines.append("")
lines.append(f"- **Starting baseline (current chronic load)**: ~{chronic_28d[-1]/4:.0f} per week proxy units")
lines.append(f"- **Marathon block peak target (60-65 mi/wk = 95-105 km/wk)**: will need ~3-4 months of disciplined +5-10% weekly ramps to reach safely")
lines.append("- Apply the **10% rule**: weekly km increase capped at +10% week-over-week. ACWR cap 1.3.")
lines.append("- Schedule a recovery week (30% km drop) every 4th week.")
lines.append("- Strict taper: 70% normal volume 2 weeks out, 50% 1 week out, race week is 25% + race itself.")
lines.append("")

import json
with open(r"C:\Users\Sagar\projects\running\analyses\training_load.json", "w") as f:
    json.dump({"avg_acwr": avg_acwr if acwrs_clean else None, "pct_in_sweet_spot": pct_in_sweet_spot if acwrs_clean else None, "n_high_ramp": len(high_ramp), "n_recovery_weeks": len(drops)}, f, indent=2)
with open(OUT, "w", encoding="utf-8") as f:
    f.write("\n".join(lines))

print()
print(f"Avg ACWR: {avg_acwr:.2f}, sweet spot: {pct_in_sweet_spot:.0f}%, risky: {pct_risky:.0f}%")
print(f"Wrote: {OUT}")
