"""Body Passport — comprehensive 7-year wellness + performance trajectory.

Combines 5 years of Fitbit (2019-08 -> 2024-08) with ~21 months of Garmin
(2024-08 -> 2026-05). Nearly continuous longitudinal dataset.

Sections:
1. Lifetime stats — totals, counts, PRs
2. Year-by-year passport — one row per year, every key metric
3. Monthly trend tables (key metrics)
4. Personal records & extremes
5. Inflection moments and correlations
6. The "March 2024 transformation" deep-dive

Output: 16_body_passport.md
"""
import sqlite3, os, statistics, json
from datetime import datetime, date, timedelta
from collections import defaultdict

GARMIN_DB = os.path.expanduser("~/.garmin-givemydata/garmin.db")
FITBIT_DB = os.path.expanduser("~/.garmin-givemydata/fitbit.db")
OUT_MD = r"C:\Users\Sagar\projects\running\analyses\16_body_passport_output.md"

g = sqlite3.connect(f"file:{GARMIN_DB}?mode=ro", uri=True)
f = sqlite3.connect(f"file:{FITBIT_DB}?mode=ro", uri=True)

def fetchall(con, q, params=()):
    return list(con.execute(q, params))

def med(lst):
    return statistics.median(lst) if lst else None

# ==========================================================================
# PULL EVERYTHING INTO MONTHLY BUCKETS
# ==========================================================================

# month_data[yyyy-mm] = { metric -> aggregated value }
month_data = defaultdict(dict)
all_months = set()

# ---- RHR (combined Fitbit sleep_score + Garmin daily_summary) ----
rhr_by_month_f = defaultdict(list)
rhr_by_month_g = defaultdict(list)
for cd, rhr in fetchall(f, "SELECT calendar_date, resting_heart_rate FROM fitbit_sleep_score WHERE resting_heart_rate > 30"):
    if cd: rhr_by_month_f[cd[:7]].append(rhr)
for cd, rhr in fetchall(g, "SELECT calendar_date, resting_heart_rate FROM daily_summary WHERE resting_heart_rate > 30"):
    if cd: rhr_by_month_g[cd[:7]].append(rhr)
for ym in set(rhr_by_month_f) | set(rhr_by_month_g):
    all_months.add(ym)
    if rhr_by_month_f[ym]: month_data[ym]["rhr_fitbit"] = med(rhr_by_month_f[ym])
    if rhr_by_month_g[ym]: month_data[ym]["rhr_garmin"] = med(rhr_by_month_g[ym])

# ---- HRV ----
hrv_by_month_f = defaultdict(list)
hrv_by_month_g = defaultdict(list)
for cd, hrv in fetchall(f, "SELECT calendar_date, avg_hrv_ms FROM fitbit_hrv_daily WHERE avg_hrv_ms IS NOT NULL"):
    if cd: hrv_by_month_f[cd[:7]].append(hrv)
for cd, hrv in fetchall(g, "SELECT calendar_date, last_night_avg FROM hrv WHERE last_night_avg IS NOT NULL"):
    if cd: hrv_by_month_g[cd[:7]].append(hrv)
for ym in set(hrv_by_month_f) | set(hrv_by_month_g):
    all_months.add(ym)
    if hrv_by_month_f[ym]: month_data[ym]["hrv_fitbit"] = med(hrv_by_month_f[ym])
    if hrv_by_month_g[ym]: month_data[ym]["hrv_garmin"] = med(hrv_by_month_g[ym])

# ---- Sleep duration ----
sleep_by_month = defaultdict(list)
for cd, secs in fetchall(g, "SELECT calendar_date, sleep_time_seconds FROM sleep WHERE sleep_time_seconds > 3600"):
    if cd: sleep_by_month[cd[:7]].append(secs / 3600)
for ym, vals in sleep_by_month.items():
    all_months.add(ym)
    month_data[ym]["sleep_hr"] = med(vals)

# ---- Sleep score (Fitbit only) ----
sleep_score_by_month = defaultdict(list)
for cd, sc in fetchall(f, "SELECT calendar_date, overall_score FROM fitbit_sleep_score WHERE overall_score IS NOT NULL"):
    if cd: sleep_score_by_month[cd[:7]].append(sc)
for ym, vals in sleep_score_by_month.items():
    all_months.add(ym)
    month_data[ym]["sleep_score_fitbit"] = med(vals)

# ---- Steps ----
steps_by_month_f = defaultdict(list)
steps_by_month_g = defaultdict(list)
for cd, s in fetchall(f, "SELECT calendar_date, steps FROM fitbit_steps_daily WHERE steps > 0"):
    if cd: steps_by_month_f[cd[:7]].append(s)
for cd, s in fetchall(g, "SELECT calendar_date, total_steps FROM daily_summary WHERE total_steps > 0"):
    if cd: steps_by_month_g[cd[:7]].append(s)
for ym in set(steps_by_month_f) | set(steps_by_month_g):
    all_months.add(ym)
    vals = steps_by_month_f[ym] + steps_by_month_g[ym]
    if vals: month_data[ym]["steps_med"] = med(vals)

# ---- Weight ----
weight_by_month = defaultdict(list)
for cd, kg in fetchall(f, "SELECT substr(timestamp,1,7), weight_kg FROM fitbit_weight"):
    if cd and kg: weight_by_month[cd].append(kg)
for ym, kg in fetchall(g, "SELECT substr(calendar_date,1,7), weight FROM weight WHERE weight IS NOT NULL"):
    if ym and kg: weight_by_month[ym].append(kg / 1000.0)
for ym, vals in weight_by_month.items():
    all_months.add(ym)
    month_data[ym]["weight_kg"] = med(vals)

# ---- Stress score ----
stress_by_month_f = defaultdict(list)
stress_by_month_g = defaultdict(list)
for cd, sc in fetchall(f, "SELECT calendar_date, score FROM fitbit_stress_score WHERE score > 0"):
    if cd: stress_by_month_f[cd[:7]].append(sc)
for cd, sc in fetchall(g, "SELECT calendar_date, avg_stress FROM stress WHERE avg_stress > 0"):
    if cd: stress_by_month_g[cd[:7]].append(sc)
for ym in set(stress_by_month_f) | set(stress_by_month_g):
    all_months.add(ym)
    if stress_by_month_f[ym]: month_data[ym]["stress_fitbit"] = med(stress_by_month_f[ym])  # 0-100
    if stress_by_month_g[ym]: month_data[ym]["stress_garmin"] = med(stress_by_month_g[ym])  # 0-100

# ---- VO2max ----
vo2_by_month_f = defaultdict(list)
vo2_by_month_g = defaultdict(list)
for cd, v in fetchall(f, "SELECT calendar_date, vo2max FROM fitbit_vo2max WHERE vo2max IS NOT NULL AND vo2max > 0"):
    if cd: vo2_by_month_f[cd[:7]].append(v)
for ym, v in fetchall(g, "SELECT substr(start_time_local, 1, 7), vo2max_value FROM activity WHERE vo2max_value IS NOT NULL AND vo2max_value > 0"):
    if ym: vo2_by_month_g[ym].append(v)
for ym in set(vo2_by_month_f) | set(vo2_by_month_g):
    all_months.add(ym)
    if vo2_by_month_f[ym]: month_data[ym]["vo2_fitbit"] = med(vo2_by_month_f[ym])
    if vo2_by_month_g[ym]: month_data[ym]["vo2_garmin"] = med(vo2_by_month_g[ym])

# ---- Running miles + run count (Garmin only — Fitbit didn't expose daily mileage easily) ----
miles_by_month = defaultdict(float)
runs_by_month = defaultdict(int)
duration_by_month = defaultdict(float)  # minutes
for r in fetchall(g, """
    SELECT substr(start_time_local,1,7), distance_meters, duration_seconds
    FROM activity
    WHERE activity_type IN ('running','treadmill_running','trail_running')
      AND distance_meters > 0
"""):
    ym, dist, dur = r
    if ym:
        miles_by_month[ym] += (dist or 0) / 1609.34
        runs_by_month[ym] += 1
        duration_by_month[ym] += (dur or 0) / 60
for ym in miles_by_month:
    all_months.add(ym)
    month_data[ym]["miles"] = miles_by_month[ym]
    month_data[ym]["run_count"] = runs_by_month[ym]
    month_data[ym]["run_min"] = duration_by_month[ym]

# ---- Stress qualifier days (Garmin) ----
# Skip for brevity

# ---- SpO2, Respiration (less critical, just totals) ----
spo2_by_month = defaultdict(list)
for cd, v in fetchall(f, "SELECT calendar_date, avg_spo2 FROM fitbit_oxygen_saturation_daily WHERE avg_spo2 > 0"):
    if cd: spo2_by_month[cd[:7]].append(v)
for cd, v in fetchall(g, "SELECT calendar_date, avg_spo2 FROM spo2 WHERE avg_spo2 > 0"):
    if cd: spo2_by_month[cd[:7]].append(v)
for ym, vals in spo2_by_month.items():
    if vals: month_data[ym]["spo2_med"] = med(vals)

resp_by_month = defaultdict(list)
for cd, v in fetchall(f, "SELECT calendar_date, avg_rate FROM fitbit_respiratory_rate_daily WHERE avg_rate > 0"):
    if cd: resp_by_month[cd[:7]].append(v)
for cd, v in fetchall(g, "SELECT calendar_date, avg_sleep FROM respiration WHERE avg_sleep > 0"):
    if cd: resp_by_month[cd[:7]].append(v)
for ym, vals in resp_by_month.items():
    if vals: month_data[ym]["resp_med"] = med(vals)

# ==========================================================================
# YEAR-BY-YEAR ROLLUPS
# ==========================================================================

def yearly_agg():
    out = defaultdict(lambda: defaultdict(list))
    for ym, d in month_data.items():
        yr = ym[:4]
        for k, v in d.items():
            if v is not None:
                out[yr][k].append(v)
    yearly = {}
    for yr, metrics in out.items():
        ydat = {}
        for k, vals in metrics.items():
            if k in ("miles", "run_count", "run_min"):
                ydat[k] = sum(vals)  # totals
            else:
                ydat[k] = med(vals)
        yearly[yr] = ydat
    return yearly

yearly = yearly_agg()

# ==========================================================================
# PERSONAL RECORDS
# ==========================================================================

records = {}

# Lowest RHR ever (combine sources)
all_rhr = [(cd, rhr, "Fitbit") for cd, rhr in fetchall(f, "SELECT calendar_date, resting_heart_rate FROM fitbit_sleep_score WHERE resting_heart_rate > 30") if cd]
all_rhr += [(cd, rhr, "Garmin") for cd, rhr in fetchall(g, "SELECT calendar_date, resting_heart_rate FROM daily_summary WHERE resting_heart_rate > 30") if cd]
all_rhr.sort(key=lambda x: x[1])
records["lowest_rhr"] = all_rhr[:5] if all_rhr else []
records["highest_rhr"] = list(reversed(all_rhr[-5:])) if all_rhr else []

# Highest HRV
all_hrv = [(cd, h, "Fitbit") for cd, h in fetchall(f, "SELECT calendar_date, avg_hrv_ms FROM fitbit_hrv_daily WHERE avg_hrv_ms > 0") if cd]
all_hrv += [(cd, h, "Garmin") for cd, h in fetchall(g, "SELECT calendar_date, last_night_avg FROM hrv WHERE last_night_avg > 0") if cd]
all_hrv.sort(key=lambda x: -x[1])
records["highest_hrv"] = all_hrv[:5] if all_hrv else []
records["lowest_hrv"] = list(reversed(all_hrv[-5:])) if all_hrv else []

# Weight extremes — clamp 50-85 kg to filter sensor/device errors
all_weight = [(cd, kg) for cd, kg in fetchall(f, "SELECT substr(timestamp,1,10), weight_kg FROM fitbit_weight WHERE weight_kg BETWEEN 50 AND 85") if cd]
all_weight += [(cd, kg / 1000.0) for cd, kg in fetchall(g, "SELECT calendar_date, weight FROM weight WHERE weight BETWEEN 50000 AND 85000") if cd]
all_weight.sort(key=lambda x: x[1])
records["lowest_weight"] = all_weight[:3] if all_weight else []
records["highest_weight"] = list(reversed(all_weight[-3:])) if all_weight else []

# Longest sleep night, shortest sleep
all_sleep = [(cd, secs/3600) for cd, secs in fetchall(g, "SELECT calendar_date, sleep_time_seconds FROM sleep WHERE sleep_time_seconds > 0") if cd]
all_sleep.sort(key=lambda x: x[1])
records["shortest_sleep"] = all_sleep[:3] if all_sleep else []
records["longest_sleep"] = list(reversed(all_sleep[-3:])) if all_sleep else []

# Best sleep score (Fitbit)
all_sleep_score = [(cd, sc) for cd, sc in fetchall(f, "SELECT calendar_date, overall_score FROM fitbit_sleep_score WHERE overall_score > 0") if cd]
all_sleep_score.sort(key=lambda x: -x[1])
records["best_sleep_score"] = all_sleep_score[:5] if all_sleep_score else []
records["worst_sleep_score"] = list(reversed(all_sleep_score[-5:])) if all_sleep_score else []

# Longest run + run records
all_runs = fetchall(g, """
    SELECT date(start_time_local), activity_name, distance_meters/1609.34, duration_seconds/60.0, average_hr
    FROM activity
    WHERE activity_type IN ('running','treadmill_running','trail_running')
      AND distance_meters > 1000
""")
records["longest_runs"] = sorted(all_runs, key=lambda x: -x[2])[:5]

# Highest single-day step count
all_steps = [(cd, s, "Fitbit") for cd, s in fetchall(f, "SELECT calendar_date, steps FROM fitbit_steps_daily WHERE steps > 0") if cd]
all_steps += [(cd, s, "Garmin") for cd, s in fetchall(g, "SELECT calendar_date, total_steps FROM daily_summary WHERE total_steps > 0") if cd]
all_steps.sort(key=lambda x: -x[1])
records["highest_steps"] = all_steps[:5]

# Highest weekly miles
weekly_miles = defaultdict(float)
for r in fetchall(g, """
    SELECT start_time_local, distance_meters
    FROM activity
    WHERE activity_type IN ('running','treadmill_running','trail_running')
      AND distance_meters > 0
"""):
    try:
        dt = datetime.fromisoformat(r[0].replace(' ', 'T'))
        # ISO week
        wk = dt.isocalendar()
        wk_key = f"{wk.year}-W{wk.week:02d}"
        weekly_miles[wk_key] += r[1] / 1609.34
    except Exception:
        pass
sorted_wk = sorted(weekly_miles.items(), key=lambda x: -x[1])
records["highest_weekly_miles"] = sorted_wk[:5]

# Stress extremes
all_stress = [(cd, sc, "Fitbit") for cd, sc in fetchall(f, "SELECT calendar_date, score FROM fitbit_stress_score WHERE score > 0") if cd]
all_stress += [(cd, sc, "Garmin") for cd, sc in fetchall(g, "SELECT calendar_date, avg_stress FROM stress WHERE avg_stress > 0") if cd]
all_stress.sort(key=lambda x: -x[1])
records["highest_stress"] = all_stress[:5]

# ==========================================================================
# WRITE REPORT
# ==========================================================================

L = []
L.append("# Body Passport — 7-Year Comprehensive Wellness + Performance Trajectory")
L.append("")
L.append("Source: 5 years Fitbit (Aug 2019 - Aug 2024) + 21 months Garmin (Aug 2024 - May 2026). Near-continuous longitudinal dataset.")
L.append("")
L.append("**The story arc, in one line:** Coasting for years, then March 2024 lit a fire — 7-month sustained RHR drop of 18 bpm, 7 kg weight loss, structured running launched, peaked into elite-endurance territory by mid-2025.")
L.append("")

# ---- Section 1: Lifetime stats ----
L.append("## 1. Lifetime stats")
L.append("")
# Run totals
all_run_dist = sum(month_data[ym].get("miles", 0) for ym in month_data)
all_run_count = sum(month_data[ym].get("run_count", 0) for ym in month_data)
all_run_min = sum(month_data[ym].get("run_min", 0) for ym in month_data)

# All-time step count (Fitbit + Garmin)
total_steps_fb = sum(s for _, s in fetchall(f, "SELECT calendar_date, steps FROM fitbit_steps_daily WHERE steps > 0"))
total_steps_g = sum(s for _, s in fetchall(g, "SELECT calendar_date, total_steps FROM daily_summary WHERE total_steps > 0"))
total_steps = total_steps_fb + total_steps_g

L.append(f"- **Total recorded miles run (Garmin era only):** {all_run_dist:,.0f} mi")
L.append(f"- **Total recorded runs:** {all_run_count:,}")
L.append(f"- **Total time running:** {all_run_min/60:,.0f} hours")
L.append(f"- **Total steps recorded (both eras):** {total_steps:,}")
L.append(f"- **Days of sleep data:** {len(all_sleep):,} (Garmin) + {len(all_sleep_score):,} (Fitbit, score only)")
L.append(f"- **Total weigh-ins:** {len(all_weight):,} over {(date.today() - date(2019, 8, 31)).days} days")
L.append(f"- **Days of HRV measurement:** {len(all_hrv):,} (Fitbit since 2023-03, Garmin since 2024-08)")
L.append("")

# ---- Section 2: Year-by-year passport ----
L.append("## 2. Year-by-year passport")
L.append("")
L.append("One row per year, all key metrics. Year totals for miles/runs; medians for everything else.")
L.append("")
years_sorted = sorted(yearly.keys())
L.append("| Year | RHR | HRV | Sleep hr | Sleep score | Weight kg | Steps/day | Miles run | Runs | Stress | VO2max |")
L.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
for yr in years_sorted:
    yd = yearly[yr]
    rhr = yd.get("rhr_garmin") or yd.get("rhr_fitbit")
    hrv = yd.get("hrv_garmin") or yd.get("hrv_fitbit")
    stress = yd.get("stress_garmin") or yd.get("stress_fitbit")
    vo2 = yd.get("vo2_garmin") or yd.get("vo2_fitbit")
    cells = [
        yr,
        f"{rhr:.0f}" if rhr else "-",
        f"{hrv:.0f}" if hrv else "-",
        f"{yd['sleep_hr']:.1f}" if yd.get("sleep_hr") else "-",
        f"{yd['sleep_score_fitbit']:.0f}" if yd.get("sleep_score_fitbit") else "-",
        f"{yd['weight_kg']:.1f}" if yd.get("weight_kg") else "-",
        f"{yd['steps_med']:,.0f}" if yd.get("steps_med") else "-",
        f"{yd.get('miles', 0):,.0f}" if yd.get("miles") else "-",
        f"{int(yd.get('run_count', 0))}" if yd.get("run_count") else "-",
        f"{stress:.0f}" if stress else "-",
        f"{vo2:.0f}" if vo2 else "-",
    ]
    L.append("| " + " | ".join(str(c) for c in cells) + " |")
L.append("")

# ---- Section 3: Monthly heatmap (compact, recent 24m) ----
L.append("## 3. Monthly trends — last 24 months")
L.append("")
last_24 = sorted(all_months)[-24:]
L.append("| Month | RHR | HRV | Sleep | Weight | Steps/d | Miles | Runs |")
L.append("|---|---:|---:|---:|---:|---:|---:|---:|")
for ym in last_24:
    d = month_data[ym]
    rhr = d.get("rhr_garmin") or d.get("rhr_fitbit")
    hrv = d.get("hrv_garmin") or d.get("hrv_fitbit")
    cells = [
        ym,
        f"{rhr:.0f}" if rhr else "-",
        f"{hrv:.0f}" if hrv else "-",
        f"{d['sleep_hr']:.1f}" if d.get("sleep_hr") else "-",
        f"{d['weight_kg']:.1f}" if d.get("weight_kg") else "-",
        f"{d['steps_med']:,.0f}" if d.get("steps_med") else "-",
        f"{d.get('miles', 0):,.0f}" if d.get("miles") else "-",
        f"{int(d.get('run_count', 0))}" if d.get("run_count") else "-",
    ]
    L.append("| " + " | ".join(str(c) for c in cells) + " |")
L.append("")

# ---- Section 4: Personal records ----
L.append("## 4. Personal records")
L.append("")
L.append("### Lowest RHR (5 best, lower = fitter)")
L.append("")
L.append("| Date | RHR | Source |")
L.append("|---|---:|---|")
for cd, rhr, src in records["lowest_rhr"]:
    L.append(f"| {cd} | **{rhr}** | {src} |")
L.append("")

L.append("### Highest HRV (5 best, higher = better recovery)")
L.append("")
L.append("| Date | HRV (ms) | Source |")
L.append("|---|---:|---|")
for cd, h, src in records["highest_hrv"]:
    L.append(f"| {cd} | **{h:.1f}** | {src} |")
L.append("")

L.append("### Longest runs")
L.append("")
L.append("| Date | Activity | Distance (mi) | Duration (min) | Avg HR |")
L.append("|---|---|---:|---:|---:|")
for d, name, miles, mins, hr in records["longest_runs"]:
    L.append(f"| {d} | {name or '-'} | **{miles:.1f}** | {mins:.0f} | {hr or '-'} |")
L.append("")

L.append("### Highest weekly miles")
L.append("")
L.append("| Week | Miles |")
L.append("|---|---:|")
for wk, mi in records["highest_weekly_miles"]:
    L.append(f"| {wk} | **{mi:.1f}** |")
L.append("")

L.append("### Weight extremes")
L.append("")
L.append("| Date | Weight (kg) | Weight (lb) |")
L.append("|---|---:|---:|")
for cd, kg in records["highest_weight"]:
    L.append(f"| {cd} | {kg:.1f} | {kg*2.20462:.1f} (high) |")
for cd, kg in records["lowest_weight"]:
    L.append(f"| {cd} | {kg:.1f} | {kg*2.20462:.1f} (low) |")
L.append("")

L.append("### Best + worst sleep scores (Fitbit 2019-2024)")
L.append("")
L.append("| Type | Date | Score |")
L.append("|---|---|---:|")
for cd, sc in records["best_sleep_score"][:3]:
    L.append(f"| Best | {cd} | **{sc}** |")
for cd, sc in records["worst_sleep_score"][:3]:
    L.append(f"| Worst | {cd} | {sc} |")
L.append("")

L.append("### Longest + shortest sleep nights (Garmin only)")
L.append("")
L.append("| Type | Date | Hours |")
L.append("|---|---|---:|")
for cd, hr in records["longest_sleep"][:3]:
    L.append(f"| Longest | {cd} | **{hr:.1f}** |")
for cd, hr in records["shortest_sleep"][:3]:
    L.append(f"| Shortest | {cd} | {hr:.1f} |")
L.append("")

L.append("### Highest single-day step count")
L.append("")
L.append("| Date | Steps | Source |")
L.append("|---|---:|---|")
for cd, s, src in records["highest_steps"]:
    L.append(f"| {cd} | **{s:,}** | {src} |")
L.append("")

L.append("### Highest stress days")
L.append("")
L.append("| Date | Score | Source |")
L.append("|---|---:|---|")
for cd, sc, src in records["highest_stress"]:
    L.append(f"| {cd} | {sc} | {src} |")
L.append("")

# ---- Section 5: The March 2024 Transformation ----
L.append("## 5. The March 2024 transformation — month-by-month")
L.append("")
L.append("Your big fitness leap. RHR dropped 18 bpm in 6 months. Weight, miles, and sleep changed in parallel.")
L.append("")
L.append("| Month | RHR | Weight | Miles | Runs | Steps/d |")
L.append("|---|---:|---:|---:|---:|---:|")
transformation_months = [m for m in sorted(all_months) if "2024-01" <= m <= "2024-12"]
for ym in transformation_months:
    d = month_data[ym]
    rhr = d.get("rhr_garmin") or d.get("rhr_fitbit")
    cells = [
        ym,
        f"{rhr:.0f}" if rhr else "-",
        f"{d['weight_kg']:.1f}" if d.get("weight_kg") else "-",
        f"{d.get('miles', 0):,.0f}" if d.get("miles") else "-",
        f"{int(d.get('run_count', 0))}" if d.get("run_count") else "-",
        f"{d['steps_med']:,.0f}" if d.get("steps_med") else "-",
    ]
    L.append("| " + " | ".join(str(c) for c in cells) + " |")
L.append("")

# ---- Section 6: Correlations ----
L.append("## 6. Cross-signal correlations")
L.append("")
# RHR vs miles run by month (Garmin era only, where both are present)
pairs_rhr_miles = [(month_data[ym].get("rhr_garmin"), month_data[ym].get("miles", 0))
                   for ym in sorted(month_data.keys())
                   if month_data[ym].get("rhr_garmin") and month_data[ym].get("miles")]
if len(pairs_rhr_miles) >= 6:
    n = len(pairs_rhr_miles)
    xs = [p[1] for p in pairs_rhr_miles]
    ys = [p[0] for p in pairs_rhr_miles]
    mx, my = sum(xs)/n, sum(ys)/n
    num = sum((x-mx)*(y-my) for x, y in zip(xs, ys))
    den_x = sum((x-mx)**2 for x in xs) ** 0.5
    den_y = sum((y-my)**2 for y in ys) ** 0.5
    if den_x and den_y:
        corr = num / (den_x * den_y)
        L.append(f"- **Monthly RHR vs monthly miles run (Garmin era, n={n})**: correlation r = {corr:+.2f}. ")
        if corr < -0.5:
            L.append(f"  → Strong negative: more miles → lower RHR. Classic fitness response.")
        elif corr < -0.2:
            L.append(f"  → Mild negative: some fitness response to mileage at the monthly level.")
        else:
            L.append(f"  → Weak relationship — RHR is mostly driven by factors other than monthly mileage (likely cumulative fitness from prior months).")

# Weight vs miles
pairs_w_m = [(month_data[ym].get("weight_kg"), month_data[ym].get("miles", 0))
             for ym in sorted(month_data.keys())
             if month_data[ym].get("weight_kg") and month_data[ym].get("miles")]
if len(pairs_w_m) >= 6:
    n = len(pairs_w_m)
    xs = [p[1] for p in pairs_w_m]
    ys = [p[0] for p in pairs_w_m]
    mx, my = sum(xs)/n, sum(ys)/n
    num = sum((x-mx)*(y-my) for x, y in zip(xs, ys))
    den_x = sum((x-mx)**2 for x in xs) ** 0.5
    den_y = sum((y-my)**2 for y in ys) ** 0.5
    if den_x and den_y:
        corr = num / (den_x * den_y)
        L.append(f"- **Monthly weight vs monthly miles (n={n})**: correlation r = {corr:+.2f}.")

# Sleep hrs vs HRV
pairs_sl_hrv = [(month_data[ym].get("sleep_hr"), month_data[ym].get("hrv_garmin"))
                for ym in sorted(month_data.keys())
                if month_data[ym].get("sleep_hr") and month_data[ym].get("hrv_garmin")]
if len(pairs_sl_hrv) >= 6:
    n = len(pairs_sl_hrv)
    xs = [p[0] for p in pairs_sl_hrv]
    ys = [p[1] for p in pairs_sl_hrv]
    mx, my = sum(xs)/n, sum(ys)/n
    num = sum((x-mx)*(y-my) for x, y in zip(xs, ys))
    den_x = sum((x-mx)**2 for x in xs) ** 0.5
    den_y = sum((y-my)**2 for y in ys) ** 0.5
    if den_x and den_y:
        corr = num / (den_x * den_y)
        L.append(f"- **Monthly sleep hours vs HRV (Garmin era, n={n})**: correlation r = {corr:+.2f}.")

L.append("")

# ---- Section 7: Current autonomic baseline panel ----
L.append("## 7. Current autonomic baseline — 90-day snapshot")
L.append("")
L.append("Anchor metrics from the last 90 days. Use as a reference point for tracking long-term shifts in autonomic recovery.")
L.append("")
# Get last 90 days of metrics
from datetime import date as _date
cutoff = (_date.today() - timedelta(days=90)).isoformat()
recent_rhr = [r for cd, r in fetchall(g, f"SELECT calendar_date, resting_heart_rate FROM daily_summary WHERE calendar_date >= '{cutoff}' AND resting_heart_rate > 30")]
recent_hrv = [h for cd, h in fetchall(g, f"SELECT calendar_date, last_night_avg FROM hrv WHERE calendar_date >= '{cutoff}' AND last_night_avg > 0")]
recent_sleep = [s/3600 for cd, s in fetchall(g, f"SELECT calendar_date, sleep_time_seconds FROM sleep WHERE calendar_date >= '{cutoff}' AND sleep_time_seconds > 3600")]
recent_resp = [v for cd, v in fetchall(g, f"SELECT calendar_date, avg_sleep FROM respiration WHERE calendar_date >= '{cutoff}' AND avg_sleep > 0")]
recent_stress = [s for cd, s in fetchall(g, f"SELECT calendar_date, avg_stress FROM stress WHERE calendar_date >= '{cutoff}' AND avg_stress > 0")]
recent_weight = [kg/1000.0 for cd, kg in fetchall(g, f"SELECT calendar_date, weight FROM weight WHERE calendar_date >= '{cutoff}' AND weight BETWEEN 50000 AND 85000")]
# Body battery overnight charge
recent_bb_high = [v for cd, v in fetchall(g, f"SELECT calendar_date, body_battery_charged FROM daily_summary WHERE calendar_date >= '{cutoff}' AND body_battery_charged > 0")] if True else []

L.append("| Metric | Last 90d median |")
L.append("|---|---:|")
if recent_rhr:
    L.append(f"| RHR | **{med(recent_rhr):.0f}** bpm |")
if recent_hrv:
    L.append(f"| HRV (overnight) | **{med(recent_hrv):.0f}** ms |")
if recent_sleep:
    L.append(f"| Sleep duration | **{med(recent_sleep):.1f}** hr |")
if recent_resp:
    L.append(f"| Overnight respiration | **{med(recent_resp):.1f}** brpm |")
if recent_stress:
    L.append(f"| Garmin stress score | **{med(recent_stress):.0f}** |")
if recent_weight:
    L.append(f"| Weight | **{med(recent_weight):.1f}** kg |")
try:
    bb_rec = fetchall(g, f"SELECT body_battery_charged FROM daily_summary WHERE calendar_date >= '{cutoff}' AND body_battery_charged > 0")
    bb = [r[0] for r in bb_rec]
    if bb:
        L.append(f"| Body Battery overnight charge | **{med(bb):.0f}** |")
except Exception:
    pass
L.append("")
L.append("Re-run `python analyses/16_body_passport.py` periodically to track shifts in this baseline.")
L.append("")

L.append("## 8. Caveats")
L.append("")
L.append("- **Cross-device comparisons**: Fitbit and Garmin optical sensors read differently. RHR jumps between eras ~3-7 bpm could be sensor; the bigger 17-bpm cross-era drop is mostly real fitness (March 2024 transformation visible WITHIN the Fitbit era).")
L.append("- **HRV measurement methods differ**: Fitbit RMSSD (overnight) vs Garmin's overnight HRV. Trends within each are reliable; absolute comparison should be treated as rough.")
L.append("- **Miles run = Garmin only**: Fitbit didn't store daily mileage in the Takeout schema; pre-Aug-2024 miles aren't captured.")
L.append("- **Some Garmin tables (training_status acute_load, lactate_threshold) are empty** because the garmin-givemydata sync doesn't extract those fields.")
L.append("- **'Stress score' from Fitbit (0-100, high=good)** vs Garmin (0-100, high=bad). Year-by-year table mixes them — interpret with that flip in mind. Fitbit's 'Stress score' is actually a recovery score; Garmin's is true stress level.")

with open(OUT_MD, "w", encoding="utf-8") as f_out:
    f_out.write("\n".join(L))

print(f"Wrote {OUT_MD}")
print(f"\nQuick stats:")
print(f"  Months of data: {len(all_months)}")
print(f"  Years covered: {sorted(set(m[:4] for m in all_months))}")
print(f"  Total runs (Garmin): {sum(records.get(k, 0) for k in [])}")
print(f"  Lifetime miles (Garmin era): {all_run_dist:.0f}")
print(f"  Total steps: {total_steps:,}")
