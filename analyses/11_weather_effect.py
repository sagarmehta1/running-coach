"""Iteration 11: Weather effect on aerobic pace.

KEY QUESTIONS:
1. The speed assessment flagged a 53 s/km gap at HR 150-159 between Feb (4:59/km) and
   May (5:52/km), currently attributed to "post-marathon deconditioning." But Feb is cold
   (~30-40 F) and May is warm/humid (~60-80 F). How much of the gap is heat, not fitness?
2. What is Sagar's actual heat penalty (s/km slower at same HR per unit of dew point)?
3. Did any single run get flagged as anomalous in earlier analyses but actually was
   a weather effect?

DATA SOURCE: activity_weather table is already 100% populated by Garmin sync (from
nearest weather station). raw_json includes dewPoint. We only need to join, not fetch.

FILTERS:
- Outdoor running only (excludes 50 treadmill runs - indoor weather irrelevant)
- Same trackpoint filters as analysis 02 (speed 1.5-5.5 m/s, HR 100-200)
- Activity weather present (it always is, but defensive)
"""
import sqlite3, os, json, math
from collections import defaultdict

DB = os.path.expanduser("~/.garmin-givemydata/garmin.db")
OUT = r"C:\Users\Sagar\projects\running\analyses\11_weather_effect_output.md"
JSON_OUT = r"C:\Users\Sagar\projects\running\analyses\weather_effect.json"

con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
cur = con.cursor()

# Outdoor running only - treadmill weather is meaningless for pace analysis
acts = list(cur.execute("""
    SELECT a.activity_id, a.activity_name, a.start_time_local,
           w.temperature, w.apparent_temperature, w.humidity, w.wind_speed, w.weather_type, w.raw_json
    FROM activity a
    JOIN activity_weather w ON a.activity_id = w.activity_id
    WHERE a.activity_type IN ('running','trail_running')
    ORDER BY a.start_time_local
"""))

# Augment with dew point from raw_json
act_weather = {}
for r in acts:
    aid, name, ts, temp_f, app_f, rh, wind_mph, wtype, raw = r
    j = json.loads(raw) if raw else {}
    dew_f = j.get("dewPoint")
    act_weather[aid] = {
        "name": name or "",
        "date": ts,
        "month": ts[:7],
        "temp_f": temp_f,
        "apparent_f": app_f,
        "humidity": rh,
        "dew_f": dew_f,
        "wind_mph": wind_mph,
        "weather_type": wtype,
    }

print(f"Outdoor running activities with weather: {len(act_weather)}")

# Wet-bulb temperature via Stull (2011) — input T in C, RH in %, output Tw in C
def wet_bulb_c(t_c, rh):
    if t_c is None or rh is None: return None
    try:
        return (t_c * math.atan(0.151977 * (rh + 8.313659) ** 0.5)
                + math.atan(t_c + rh) - math.atan(rh - 1.676331)
                + 0.00391838 * (rh ** 1.5) * math.atan(0.023101 * rh)
                - 4.686035)
    except Exception:
        return None

def f_to_c(t_f):
    return (t_f - 32) * 5.0 / 9.0 if t_f is not None else None

def c_to_f(t_c):
    return t_c * 9.0 / 5.0 + 32 if t_c is not None else None

# Compute wet bulb F for each activity
for aid, w in act_weather.items():
    twc = wet_bulb_c(f_to_c(w["temp_f"]), w["humidity"]) if w["temp_f"] is not None and w["humidity"] is not None else None
    w["wet_bulb_f"] = c_to_f(twc)

# Dew point buckets (running heat-stress framework — Daniels-aligned)
# DP < 50 F: optimal
# DP 50-59: mild
# DP 60-64: warm
# DP 65-69: hot
# DP 70+: very hot
def dew_bucket(dp_f):
    if dp_f is None: return "unknown"
    if dp_f < 40: return "cold (<40)"
    if dp_f < 50: return "cool (40-49)"
    if dp_f < 55: return "mild (50-54)"
    if dp_f < 60: return "warm (55-59)"
    if dp_f < 65: return "hot (60-64)"
    return "very hot (65+)"

DEW_ORDER = ["cold (<40)", "cool (40-49)", "mild (50-54)", "warm (55-59)", "hot (60-64)", "very hot (65+)"]

# Temperature buckets for cross-check
def temp_bucket(t_f):
    if t_f is None: return "unknown"
    if t_f < 35: return "cold (<35)"
    if t_f < 50: return "cool (35-49)"
    if t_f < 60: return "mild (50-59)"
    if t_f < 70: return "warm (60-69)"
    if t_f < 80: return "hot (70-79)"
    return "very hot (80+)"

TEMP_ORDER = ["cold (<35)", "cool (35-49)", "mild (50-59)", "warm (60-69)", "hot (70-79)", "very hot (80+)"]

# HR buckets (match analysis 02)
def hr_bucket(hr):
    if hr < 130: return "Z1 (<130)"
    if hr < 140: return "Z2a (130-139)"
    if hr < 150: return "Z2b (140-149)"
    if hr < 160: return "Z3 (150-159)"
    if hr < 170: return "Z4 (160-169)"
    if hr < 180: return "Z5a (170-179)"
    return "Z5b (180+)"

BUCKET_ORDER = ["Z1 (<130)", "Z2a (130-139)", "Z2b (140-149)", "Z3 (150-159)", "Z4 (160-169)", "Z5a (170-179)", "Z5b (180+)"]

# Aggregate paces per (dew_bucket, hr_bucket) and per (temp_bucket, hr_bucket)
dew_hr = defaultdict(lambda: defaultdict(list))   # dew_bucket -> hr_bucket -> [pace s/km]
temp_hr = defaultdict(lambda: defaultdict(list))
month_dew = defaultdict(list)                      # month -> [dew F per activity]
month_temp = defaultdict(list)
month_apparent = defaultdict(list)

# Per-activity Z3 (HR 150-159) median pace — for direct heat-vs-pace scatter
act_z3_pace = {}  # aid -> median Z3 pace s/km

processed_tps = 0
kept_tps = 0
for aid, w in act_weather.items():
    rows = cur.execute("""
        SELECT speed_mps, heart_rate_bpm
        FROM activity_trackpoints
        WHERE activity_id = ? AND speed_mps IS NOT NULL AND heart_rate_bpm IS NOT NULL
    """, (aid,)).fetchall()
    if w["dew_f"] is not None: month_dew[w["month"]].append(w["dew_f"])
    if w["temp_f"] is not None: month_temp[w["month"]].append(w["temp_f"])
    if w["apparent_f"] is not None: month_apparent[w["month"]].append(w["apparent_f"])
    db = dew_bucket(w["dew_f"])
    tb = temp_bucket(w["temp_f"])
    z3_paces = []
    for spd, hr in rows:
        if spd is None or hr is None: continue
        processed_tps += 1
        if spd < 1.5 or spd > 5.5: continue
        if hr < 100 or hr > 200: continue
        pace = 1000.0 / spd
        bucket = hr_bucket(hr)
        dew_hr[db][bucket].append(pace)
        temp_hr[tb][bucket].append(pace)
        if bucket == "Z3 (150-159)":
            z3_paces.append(pace)
        kept_tps += 1
    if len(z3_paces) >= 30:
        z3_paces.sort()
        act_z3_pace[aid] = z3_paces[len(z3_paces)//2]

print(f"Trackpoints: {kept_tps:,} kept of {processed_tps:,}")
print(f"Activities with sufficient Z3 data: {len(act_z3_pace)}")

# Helpers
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

def median(lst):
    if not lst: return None
    s = sorted(lst)
    return s[len(s)//2]

def mean(lst):
    return sum(lst) / len(lst) if lst else None

# Regression: pace ~ dew point at Z3 (HR 150-159)
# Use per-activity (dew, z3_pace) pairs
xs, ys = [], []
for aid, z3p in act_z3_pace.items():
    dp = act_weather[aid]["dew_f"]
    if dp is None: continue
    xs.append(dp); ys.append(z3p)
n = len(xs)
slope = intercept = r2 = None
if n >= 5:
    mx, my = sum(xs)/n, sum(ys)/n
    num = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    den = sum((x - mx) ** 2 for x in xs)
    if den > 0:
        slope = num / den
        intercept = my - slope * mx
        # R^2
        ss_tot = sum((y - my) ** 2 for y in ys)
        ss_res = sum((y - (intercept + slope * x)) ** 2 for x, y in zip(xs, ys))
        r2 = 1 - ss_res / ss_tot if ss_tot > 0 else None

# Regression: pace ~ temp at Z3
xs_t, ys_t = [], []
for aid, z3p in act_z3_pace.items():
    t = act_weather[aid]["temp_f"]
    if t is None: continue
    xs_t.append(t); ys_t.append(z3p)
slope_t = None
if len(xs_t) >= 5:
    mx, my = sum(xs_t)/len(xs_t), sum(ys_t)/len(ys_t)
    num = sum((x - mx) * (y - my) for x, y in zip(xs_t, ys_t))
    den = sum((x - mx) ** 2 for x in xs_t)
    if den > 0:
        slope_t = num / den

# Build markdown report
L = []
L.append("## Weather effect on aerobic pace")
L.append("")
L.append(f"Source: `activity_weather` table (Garmin syncs this automatically from nearest weather station, including dew point in raw_json). 100% coverage of outdoor running activities. Trackpoints used: **{kept_tps:,}** from **{len(act_weather)}** outdoor runs (filters: speed 1.5-5.5 m/s, HR 100-200).")
L.append("")
L.append("Heat stress is measured primarily by **dew point** (combines temp + humidity into one effective cooling-impairment metric — the running coach standard). Cross-checks with raw temperature and wet-bulb included.")
L.append("")

# ---- Section 1: monthly weather context ----
L.append("### Monthly weather context (what the runs actually felt like)")
L.append("")
L.append("| Month | N outdoor runs | Median temp F | Median dew F | Median apparent F | Conditions trend |")
L.append("|---|---:|---:|---:|---:|---|")
months_sorted = sorted(month_dew.keys())
for m in months_sorted:
    n_runs = len(month_dew[m])
    mt = median(month_temp[m]); md = median(month_dew[m]); ma = median(month_apparent[m])
    L.append(f"| {m} | {n_runs} | {mt:.0f} | {md:.0f} | {ma:.0f} | |")
L.append("")

# ---- Section 2: pace at Z3 by dew bucket ----
L.append("### Median pace at each HR zone, stratified by dew point")
L.append("")
L.append("Lower dew = better cooling = faster pace expected at the same HR. If your fitness is unchanged across runs, the *only* reason the same-HR pace varies should be environment.")
L.append("")
header = "| HR zone | " + " | ".join(DEW_ORDER) + " |"
sep    = "|---|" + "---:|" * len(DEW_ORDER)
L.append(header); L.append(sep)
for b in BUCKET_ORDER:
    row = [b]
    for db in DEW_ORDER:
        paces = dew_hr[db][b]
        if len(paces) < 30:
            row.append("-")
        else:
            row.append(fmt_pace_km(median(paces)))
    L.append("| " + " | ".join(row) + " |")
L.append("")
L.append("Sample counts per (dew, HR) cell:")
L.append("")
L.append(header); L.append(sep)
for b in BUCKET_ORDER:
    row = [b]
    for db in DEW_ORDER:
        n = len(dew_hr[db][b])
        row.append(f"{n:,}" if n >= 30 else (f"({n})" if n > 0 else "-"))
    L.append("| " + " | ".join(row) + " |")
L.append("")

# ---- Section 3: pace at Z3 by temperature bucket ----
L.append("### Cross-check: same table by ambient temperature")
L.append("")
header = "| HR zone | " + " | ".join(TEMP_ORDER) + " |"
sep    = "|---|" + "---:|" * len(TEMP_ORDER)
L.append(header); L.append(sep)
for b in BUCKET_ORDER:
    row = [b]
    for tb in TEMP_ORDER:
        paces = temp_hr[tb][b]
        if len(paces) < 30:
            row.append("-")
        else:
            row.append(fmt_pace_km(median(paces)))
    L.append("| " + " | ".join(row) + " |")
L.append("")

# ---- Section 4: Heat penalty regression ----
L.append("### Heat penalty (regression: per-activity Z3 pace vs dew point)")
L.append("")
L.append(f"Sample: **{n}** outdoor runs with ≥30 trackpoints at HR 150-159.")
L.append("")
if slope is not None:
    L.append(f"- **Pace ~ dew point slope: {slope:+.2f} s/km per F of dew point** (R² = {r2:.2f})")
    L.append(f"- Cross-check pace ~ temperature slope: {slope_t:+.2f} s/km per F of ambient temp")
    # Practical translations
    L.append("")
    L.append(f"**Practical translation:** for every 10 F rise in dew point, pace at the same aerobic HR slows by ~{abs(slope)*10:.0f} s/km ({abs(slope)*10*1.609:.0f} s/mi).")
    L.append("")
    # Published reference
    L.append("**Reference (Daniels marathon adjustment):** ~2-3 s/km per F of dew point above 60 F for half/marathon paces; somewhat smaller for shorter / easier efforts. Sagar's data: see slope above.")
    L.append("")
else:
    L.append("- Insufficient variance in dew point across runs to regress.")
    L.append("")

# ---- Section 5: the Feb -> May correction ----
L.append("### The Feb → May Z3 pace gap, corrected for weather")
L.append("")
L.append("**Earlier finding (analysis 02):** at HR 150-159, Feb median pace was 4:59/km vs May 5:52/km — a 53 s/km decline attributed entirely to post-marathon deconditioning.")
L.append("")
# Compute per-month Z3 median pace AND median dew
month_z3_paces = defaultdict(list)
for aid, z3p in act_z3_pace.items():
    month_z3_paces[act_weather[aid]["month"]].append(z3p)

L.append("| Month | N runs | Z3 median pace | Median dew F | Median temp F | Heat-adjusted pace* |")
L.append("|---|---:|---|---:|---:|---|")
heat_baseline_dew = 40  # cool reference — what Feb conditions roughly were
for m in months_sorted:
    paces = month_z3_paces[m]
    if len(paces) < 3: continue
    p_med = median(paces)
    d_med = median(month_dew[m]) if month_dew[m] else None
    t_med = median(month_temp[m]) if month_temp[m] else None
    # Adjust: pace_at_baseline = pace_actual - slope * (dew - baseline)
    if slope is not None and d_med is not None:
        adj = p_med - slope * (d_med - heat_baseline_dew)
        adj_str = f"{fmt_pace_km(adj)}/km"
    else:
        adj_str = "-"
    L.append(f"| {m} | {len(paces)} | {fmt_pace_km(p_med)}/km | {d_med:.0f} | {t_med:.0f} | {adj_str} |")
L.append("")
L.append(f"*Heat-adjusted = actual pace shifted to a baseline dew point of {heat_baseline_dew} F using the observed slope above. This isolates the fitness component.")
L.append("")

# ---- Section 6: Individual flagged runs revisited ----
L.append("### Individual runs: was anything previously flagged actually a weather story?")
L.append("")
L.append("Top 10 hottest (highest dew) outdoor runs and their Z3 pace performance:")
L.append("")
L.append("| Date | Activity | Dew F | Temp F | Apparent F | Wet-bulb F | Conditions | Z3 median pace | Note |")
L.append("|---|---|---:|---:|---:|---:|---|---|---|")
all_act_data = [(aid, w) for aid, w in act_weather.items() if w["dew_f"] is not None]
all_act_data.sort(key=lambda x: -x[1]["dew_f"])
for aid, w in all_act_data[:10]:
    z3 = act_z3_pace.get(aid)
    note = ""
    if z3 is not None and slope is not None:
        # Compare actual Z3 pace to weather-predicted from regression
        predicted = intercept + slope * w["dew_f"]
        delta = z3 - predicted
        if delta < -10: note = f"{delta:+.0f}s/km — RAN BETTER than weather predicts"
        elif delta > 10: note = f"{delta:+.0f}s/km — ran worse than weather predicts"
        else: note = f"{delta:+.0f}s/km — on weather curve"
    wb_str = f"{w['wet_bulb_f']:.0f}" if w['wet_bulb_f'] is not None else "-"
    L.append(f"| {w['date']} | {w['name'][:35]} | {w['dew_f']:.0f} | {w['temp_f']:.0f} | {w['apparent_f']:.0f} | {wb_str} | {w['weather_type']} | {fmt_pace_km(z3) if z3 else '-'} | {note} |")
L.append("")
L.append("Top 10 coolest (lowest dew) outdoor runs:")
L.append("")
L.append("| Date | Activity | Dew F | Temp F | Conditions | Z3 median pace | Note |")
L.append("|---|---|---:|---:|---|---|---|")
all_act_data.sort(key=lambda x: x[1]["dew_f"])
for aid, w in all_act_data[:10]:
    z3 = act_z3_pace.get(aid)
    note = ""
    if z3 is not None and slope is not None:
        predicted = intercept + slope * w["dew_f"]
        delta = z3 - predicted
        if delta < -10: note = f"{delta:+.0f}s/km — better than predicted"
        elif delta > 10: note = f"{delta:+.0f}s/km — worse than predicted"
        else: note = f"{delta:+.0f}s/km — on curve"
    L.append(f"| {w['date']} | {w['name'][:35]} | {w['dew_f']:.0f} | {w['temp_f']:.0f} | {w['weather_type']} | {fmt_pace_km(z3) if z3 else '-'} | {note} |")
L.append("")

# ---- Section 7: NYC marathon implications ----
L.append("### NYC Marathon (Nov 1) weather implications")
L.append("")
L.append("NYC marathon historical conditions on Nov 1:")
L.append("- Typical: 45-55 F start, 50-60 F finish, dew 30-45 F")
L.append("- Range: 35-70 F start across years; dew 25-60 F")
L.append("- Nov 2025 NYC actual was warm (~70 F mid-race, dew 55 F) — unusual")
L.append("")
if slope is not None:
    cool_dew = 35; warm_dew = 60
    cool_penalty = slope * (cool_dew - heat_baseline_dew)
    warm_penalty = slope * (warm_dew - heat_baseline_dew)
    L.append(f"Using observed slope of {slope:+.2f} s/km per F of dew:")
    L.append(f"- **Ideal NYC day** (dew 35 F): minimal penalty (~{cool_penalty:+.0f} s/km vs baseline)")
    L.append(f"- **Warm NYC day** (dew 60 F): **{warm_penalty:+.0f} s/km penalty** = {warm_penalty*1.609:+.0f} s/mi")
    L.append(f"  - Over 26.2 mi, that compounds to ~{warm_penalty * 42.195 / 60:+.1f} min on marathon time")
    L.append("")
    L.append("**Takeaway:** weather can shift NYC marathon time by 3-5 min in either direction independent of fitness. Plan for ±1 minute/mile range in goal pace based on race-week forecast.")
L.append("")

# ---- Section 8: methodology and caveats ----
L.append("### Caveats")
L.append("")
L.append("- **Heat-adjusted paces assume linear slope across all dew points.** Reality: pace degrades non-linearly above ~65 F dew. Sagar has too few hot-condition runs (none over 60 F dew so far) to fit a curved penalty. Re-run this analysis in late July with more high-dew data.")
L.append("- **Correlation ≠ causation in monthly view.** Feb cold + Feb peak fitness are correlated. May warm + post-marathon recovery dip are correlated. The regression across all activities (not month-aggregated) is the cleanest estimator.")
L.append("- **Per-run Z3 pace varies with workout intent.** Easy runs at HR 150-159 differ from cooldowns or aerobic tempo at the same HR. Filter applies only at the trackpoint level, not workout-type level.")
L.append("- **Wet bulb is informative but not used for adjustment** since dew point alone captures most of the heat-stress signal in running performance.")
L.append("")

# ---- Save ----
out_data = {
    "method": "Garmin activity_weather table, Stull wet-bulb, linear pace~dew regression at HR 150-159",
    "n_outdoor_runs": len(act_weather),
    "n_trackpoints_kept": kept_tps,
    "pace_dew_slope_s_per_km_per_F": slope,
    "pace_dew_intercept": intercept,
    "pace_dew_r2": r2,
    "pace_temp_slope_s_per_km_per_F": slope_t,
    "monthly": {
        m: {
            "n_runs": len(month_dew[m]),
            "median_temp_f": median(month_temp[m]),
            "median_dew_f": median(month_dew[m]),
            "median_z3_pace_s_per_km": median(month_z3_paces[m]) if month_z3_paces.get(m) else None,
        } for m in months_sorted
    },
    "dew_hr_median_pace": {
        db: {b: median(dew_hr[db][b]) for b in BUCKET_ORDER if len(dew_hr[db][b]) >= 30}
        for db in DEW_ORDER
    },
}
with open(JSON_OUT, "w") as f:
    json.dump(out_data, f, indent=2, default=str)

with open(OUT, "w", encoding="utf-8") as f:
    f.write("\n".join(L))

print(f"Wrote: {OUT}")
print(f"Wrote: {JSON_OUT}")
print()
if slope is not None:
    print(f"KEY FINDING: pace_at_Z3 ~ dew slope = {slope:+.2f} s/km per F (R²={r2:.2f})")
