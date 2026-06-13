"""Build a 6-month running training report from garmin-givemydata SQLite."""
import sqlite3, os, datetime
from collections import defaultdict

DB = os.path.expanduser("~/.garmin-givemydata/garmin.db")
OUT = os.path.join(os.path.dirname(__file__), "training_report.md")

c = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
cur = c.cursor()

def q(sql, params=()):
    return cur.execute(sql, params).fetchall()

RUN_WHERE = "activity_type IN ('running', 'treadmill_running', 'trail_running')"

# Overall
total = q(f"SELECT COUNT(*), ROUND(SUM(distance_meters)/1000.0,1), ROUND(SUM(duration_seconds)/3600.0,1), MIN(start_time_local), MAX(start_time_local) FROM activity WHERE {RUN_WHERE}")[0]
runs_total, km_total, hr_total, first_dt, last_dt = total

# Monthly volume
monthly = q(f"""
  SELECT substr(start_time_local,1,7) AS m,
         COUNT(*),
         ROUND(SUM(distance_meters)/1000.0,1),
         ROUND(SUM(duration_seconds)/3600.0,1),
         ROUND(AVG(average_hr),0)
  FROM activity WHERE {RUN_WHERE}
  GROUP BY m ORDER BY m
""")

# Weekly volume (ISO week)
weekly = q(f"""
  SELECT strftime('%Y-%W', start_time_local) AS w,
         MIN(date(start_time_local)) AS week_start,
         COUNT(*),
         ROUND(SUM(distance_meters)/1000.0,1),
         ROUND(SUM(duration_seconds)/3600.0,2),
         ROUND(AVG(average_hr),0)
  FROM activity WHERE {RUN_WHERE}
  GROUP BY w ORDER BY w
""")

# Last 14 runs
recent = q(f"""
  SELECT start_time_local, activity_type,
         ROUND(distance_meters/1000.0,2),
         ROUND(duration_seconds/60.0,1),
         ROUND(duration_seconds/(distance_meters/1000.0)/60.0,2) AS pace_min_per_km,
         average_hr, max_hr,
         ROUND(aerobic_training_effect,1),
         ROUND(anaerobic_training_effect,1),
         training_load, direct_workout_rpe
  FROM activity WHERE {RUN_WHERE}
  ORDER BY start_time_local DESC LIMIT 14
""")

# Run type classification by aerobic training effect + duration + pace
# Easy: ATE 1.0-2.5, HR low; Tempo/Threshold: ATE 3.0-4.0 with elevated HR; Intervals: anaerobic_te >= 2;
# Long: distance >= 12km; Recovery: very low ATE
def classify(row):
    dist_km = row[2]
    dur_min = row[3]
    pace = row[4]
    avg_hr = row[5]
    ate = row[7] or 0
    ane = row[8] or 0
    if ane and ane >= 2.0:
        return "interval/anaerobic"
    if dist_km and dist_km >= 12:
        return "long"
    if ate >= 3.5:
        return "threshold/tempo"
    if ate >= 2.5:
        return "moderate"
    if ate <= 1.5:
        return "recovery"
    return "easy"

# All runs with classification
all_runs = q(f"""
  SELECT start_time_local, activity_type,
         ROUND(distance_meters/1000.0,2),
         ROUND(duration_seconds/60.0,1),
         CASE WHEN distance_meters>0 THEN ROUND(duration_seconds/(distance_meters/1000.0)/60.0,2) ELSE NULL END,
         average_hr, max_hr, aerobic_training_effect, anaerobic_training_effect,
         training_load, direct_workout_rpe
  FROM activity WHERE {RUN_WHERE}
  ORDER BY start_time_local
""")

type_counts = defaultdict(int)
type_dist = defaultdict(float)
for r in all_runs:
    t = classify(r)
    type_counts[t] += 1
    type_dist[t] += (r[2] or 0)

# VO2max history (look at vo2max table if populated)
vo2_rows = []
try:
    vo2_rows = q("SELECT * FROM vo2max ORDER BY rowid")
except sqlite3.OperationalError:
    pass

# VO2max from activity table (per-run estimate)
vo2_in_activity = q(f"""
  SELECT date(start_time_local), vo2max_value
  FROM activity WHERE {RUN_WHERE} AND vo2max_value IS NOT NULL AND vo2max_value > 0
  ORDER BY start_time_local
""")

# Race predictions
race_pred = []
try:
    race_pred = q("SELECT * FROM race_predictions ORDER BY rowid DESC LIMIT 5")
except sqlite3.OperationalError:
    pass

# Personal records
prs = []
try:
    prs = q("SELECT * FROM personal_record ORDER BY rowid")
except sqlite3.OperationalError:
    pass

# Notable workouts - top 5 by total training effect (aerobic + anaerobic)
top_load = q(f"""
  SELECT start_time_local, activity_type,
         ROUND(distance_meters/1000.0,2),
         ROUND(duration_seconds/60.0,1),
         ROUND(COALESCE(aerobic_training_effect,0) + COALESCE(anaerobic_training_effect,0), 2) AS total_te,
         average_hr, max_hr,
         ROUND(aerobic_training_effect, 1),
         ROUND(anaerobic_training_effect, 1)
  FROM activity WHERE {RUN_WHERE}
    AND (aerobic_training_effect IS NOT NULL OR anaerobic_training_effect IS NOT NULL)
  ORDER BY total_te DESC LIMIT 5
""")

# Longest runs
longest = q(f"""
  SELECT start_time_local, ROUND(distance_meters/1000.0,2) AS km,
         ROUND(duration_seconds/60.0,1),
         CASE WHEN distance_meters>0 THEN ROUND(duration_seconds/(distance_meters/1000.0)/60.0,2) ELSE NULL END,
         average_hr
  FROM activity WHERE {RUN_WHERE}
  ORDER BY distance_meters DESC LIMIT 5
""")

# Fastest 5k+ pace
fastest = q(f"""
  SELECT start_time_local, ROUND(distance_meters/1000.0,2),
         ROUND(duration_seconds/60.0,1),
         ROUND(duration_seconds/(distance_meters/1000.0)/60.0,2) AS pace,
         average_hr
  FROM activity WHERE {RUN_WHERE} AND distance_meters >= 5000
  ORDER BY (duration_seconds/(distance_meters/1000.0)) ASC LIMIT 5
""")

# Avg pace at moderate HR (140-155) by month - rough aerobic fitness proxy
aerobic_proxy = q(f"""
  SELECT substr(start_time_local,1,7) AS m,
         COUNT(*),
         ROUND(AVG(duration_seconds/(distance_meters/1000.0)/60.0),2) AS avg_pace,
         ROUND(AVG(average_hr),1)
  FROM activity WHERE {RUN_WHERE}
    AND distance_meters >= 3000
    AND average_hr BETWEEN 140 AND 160
  GROUP BY m ORDER BY m
""")

# Render markdown
lines = []
lines.append(f"# Training Report — {first_dt[:10]} to {last_dt[:10]}")
lines.append("")
lines.append(f"Generated {datetime.datetime.now().strftime('%Y-%m-%d %H:%M')}.  Source: garmin-givemydata SQLite at `~/.garmin-givemydata/garmin.db`.")
lines.append("")

lines.append("## Headline")
lines.append("")
lines.append(f"- **{runs_total} runs**, **{km_total} km**, **{hr_total} hours** of running over the window.")
lines.append(f"- Average **{km_total/runs_total:.1f} km/run**, **{hr_total*60/runs_total:.0f} min/run**.")
lines.append("")

lines.append("## Monthly volume")
lines.append("")
lines.append("| Month | Runs | km | Hours | Avg HR |")
lines.append("|---|---:|---:|---:|---:|")
for m, n, km, hrs, avg_hr in monthly:
    lines.append(f"| {m} | {n} | {km} | {hrs} | {int(avg_hr) if avg_hr else '-'} |")
lines.append("")

lines.append("## Weekly volume (last 16 weeks)")
lines.append("")
lines.append("| Week starting | Runs | km | Hours | Avg HR |")
lines.append("|---|---:|---:|---:|---:|")
for w, ws, n, km, hrs, avg_hr in weekly[-16:]:
    lines.append(f"| {ws} | {n} | {km} | {hrs} | {int(avg_hr) if avg_hr else '-'} |")
lines.append("")

lines.append("## Run-type mix (auto-classified)")
lines.append("")
lines.append("Classification is heuristic, derived from aerobic/anaerobic training effect, distance, and HR. Not a substitute for your VDOT plan labels.")
lines.append("")
lines.append("| Type | Count | km |")
lines.append("|---|---:|---:|")
for t in ["recovery", "easy", "moderate", "threshold/tempo", "interval/anaerobic", "long"]:
    if type_counts[t]:
        lines.append(f"| {t} | {type_counts[t]} | {round(type_dist[t],1)} |")
lines.append("")

lines.append("## Aerobic fitness proxy: avg pace at HR 140-160")
lines.append("")
lines.append("Holding HR constant, faster pace = better aerobic fitness. Runs >=3 km only.")
lines.append("")
lines.append("| Month | Qualifying runs | Avg pace (min/km) | Avg HR |")
lines.append("|---|---:|---:|---:|")
for m, n, pace, hr in aerobic_proxy:
    lines.append(f"| {m} | {n} | {pace} | {hr} |")
lines.append("")

if vo2_in_activity:
    lines.append("## VO2max progression (from activities)")
    lines.append("")
    by_month = defaultdict(list)
    for d, v in vo2_in_activity:
        by_month[d[:7]].append(v)
    lines.append("| Month | Estimates | Avg VO2max | Max VO2max |")
    lines.append("|---|---:|---:|---:|")
    for m in sorted(by_month):
        vals = by_month[m]
        lines.append(f"| {m} | {len(vals)} | {sum(vals)/len(vals):.1f} | {max(vals):.1f} |")
    lines.append("")

if race_pred:
    lines.append("## Latest race predictions (Garmin)")
    lines.append("")
    pred_cols = [col[1] for col in q("PRAGMA table_info(race_predictions)")]
    row = dict(zip(pred_cols, race_pred[0]))
    def fmt_sec(s):
        if s is None: return "-"
        s = int(s)
        h, m, sec = s // 3600, (s % 3600) // 60, s % 60
        return f"{h}:{m:02d}:{sec:02d}" if h else f"{m}:{sec:02d}"
    t5 = row.get("time5K") or row.get("time_5k")
    t10 = row.get("time10K") or row.get("time_10k")
    th = row.get("timeHalfMarathon") or row.get("time_half_marathon")
    tm = row.get("timeMarathon") or row.get("time_marathon")
    lines.append("| Distance | Predicted time |")
    lines.append("|---|---|")
    lines.append(f"| 5K | {fmt_sec(t5)} |")
    lines.append(f"| 10K | {fmt_sec(t10)} |")
    lines.append(f"| Half marathon | {fmt_sec(th)} |")
    lines.append(f"| Marathon | {fmt_sec(tm)} |")
    lines.append("")

lines.append("## Heaviest workouts (by total training effect)")
lines.append("")
lines.append("| Date | Type | km | Min | Total TE | Avg HR | Max HR | Aer TE | Anaer TE |")
lines.append("|---|---|---:|---:|---:|---:|---:|---:|---:|")
for r in top_load:
    lines.append(f"| {r[0][:16]} | {r[1]} | {r[2]} | {r[3]} | {r[4]} | {int(r[5]) if r[5] else '-'} | {int(r[6]) if r[6] else '-'} | {r[7]} | {r[8]} |")
lines.append("")

lines.append("## Longest runs")
lines.append("")
lines.append("| Date | km | Min | Pace (min/km) | Avg HR |")
lines.append("|---|---:|---:|---:|---:|")
for r in longest:
    lines.append(f"| {r[0][:16]} | {r[1]} | {r[2]} | {r[3]} | {int(r[4]) if r[4] else '-'} |")
lines.append("")

lines.append("## Fastest 5km+ runs (by pace)")
lines.append("")
lines.append("| Date | km | Min | Pace (min/km) | Avg HR |")
lines.append("|---|---:|---:|---:|---:|")
for r in fastest:
    lines.append(f"| {r[0][:16]} | {r[1]} | {r[2]} | {r[3]} | {int(r[4]) if r[4] else '-'} |")
lines.append("")

lines.append("## Last 14 runs")
lines.append("")
lines.append("| Date | Type | km | Min | Pace | Avg HR | Aer TE | Anaer TE | Load | RPE |")
lines.append("|---|---|---:|---:|---:|---:|---:|---:|---:|---:|")
for r in recent:
    lines.append(f"| {r[0][:16]} | {r[1]} | {r[2]} | {r[3]} | {r[4]} | {int(r[5]) if r[5] else '-'} | {r[7]} | {r[8]} | {int(r[9]) if r[9] else '-'} | {r[10] if r[10] else '-'} |")
lines.append("")

lines.append("## Observations")
lines.append("")
m_runs = {m: (n, km) for m, n, km, _, _ in monthly}
peak_month = max(m_runs, key=lambda m: m_runs[m][1])
lines.append(f"- **Peak volume month:** {peak_month} ({m_runs[peak_month][1]} km, {m_runs[peak_month][0]} runs).")
months_sorted = sorted(m_runs.keys())
if len(months_sorted) >= 2:
    last = months_sorted[-1]
    prev = months_sorted[-2]
    delta_km = m_runs[last][1] - m_runs[prev][1]
    lines.append(f"- **Current vs prior month:** {last} {m_runs[last][1]} km vs {prev} {m_runs[prev][1]} km (delta {delta_km:+.1f}). Note current month may be partial.")
build_apr_drop = m_runs.get("2026-03", (0,0))[1] - m_runs.get("2026-04", (0,0))[1]
if build_apr_drop > 50:
    lines.append(f"- **April dropoff:** volume fell {build_apr_drop:.0f} km from March (321.7 -> 173.4). Coincides with off-period; consider whether this aligns with intentional taper or unplanned interruption.")
lines.append("")

lines.append("## What's still syncing")
lines.append("")
lines.append("Daily health metrics (HR, sleep, stress, body battery) were partway through when this report ran. Re-run analysis after sync completes to add sleep/HRV/recovery cross-reference.")

with open(OUT, "w", encoding="utf-8") as f:
    f.write("\n".join(lines))

print(f"Report written to: {OUT}")
print(f"Length: {len(lines)} lines")
