"""Long-term HR + RHR trajectory — combines 5 years of Fitbit (Aug 2019 - Aug 2024)
with 21+ months of Garmin (Aug 2024 - May 2026). NEARLY CONTINUOUS 7-year dataset
with only a ~13-day gap between Fitbit's final sync and Garmin's first.

IMPORTANT CONTEXT:
- 13-day gap Aug 2024 around device switch.
- Different sensors (Fitbit optical vs Garmin optical/chest) → absolute HR differs
  between eras. Trend-within-era is meaningful; cross-era comparison needs caution.

OUTPUTS:
- Monthly median RHR trajectory (full 7 years)
- Year-over-year typical daily HR curve
- Detection of inflection points (RHR shifts)
- Awakening HR pattern evolution
- Evening HR (sympathetic load) evolution
- Weight trajectory
- Activity-day vs rest-day HR
"""
import sqlite3, os, statistics, json
from datetime import datetime, date, timedelta
from collections import defaultdict

GARMIN_DB = os.path.expanduser("~/.garmin-givemydata/garmin.db")
FITBIT_DB = os.path.expanduser("~/.garmin-givemydata/fitbit.db")
OUT_MD = r"C:\Users\Sagar\projects\running\analyses\15_longterm_hr_trajectory_output.md"

gcon = sqlite3.connect(f"file:{GARMIN_DB}?mode=ro", uri=True)
fcon = sqlite3.connect(f"file:{FITBIT_DB}?mode=ro", uri=True)
gcur = gcon.cursor()
fcur = fcon.cursor()

# =====================================================================
# 1) Monthly median RHR from both eras
# =====================================================================
# Fitbit: sleep_score.resting_heart_rate (daily, derived during sleep)
# Garmin: daily_summary.resting_heart_rate (daily, derived during sleep)
# These should be roughly comparable but absolute may differ ~3-7 bpm.

monthly_rhr = defaultdict(lambda: {"fitbit": [], "garmin": []})

for r in fcur.execute("""
    SELECT calendar_date, resting_heart_rate
    FROM fitbit_sleep_score
    WHERE resting_heart_rate IS NOT NULL AND resting_heart_rate > 30
"""):
    cd, rhr = r
    if not cd: continue
    ym = cd[:7]
    monthly_rhr[ym]["fitbit"].append(rhr)

for r in gcur.execute("""
    SELECT calendar_date, resting_heart_rate
    FROM daily_summary
    WHERE resting_heart_rate IS NOT NULL AND resting_heart_rate > 30
"""):
    cd, rhr = r
    if not cd: continue
    ym = cd[:7]
    monthly_rhr[ym]["garmin"].append(rhr)

def med(lst):
    return statistics.median(lst) if lst else None

months_sorted = sorted(monthly_rhr.keys())

# Find structural inflection points (3-month rolling median changes >3 bpm)
inflections = []
rolling_3m = []
all_months_with_data = [m for m in months_sorted if monthly_rhr[m]["fitbit"] or monthly_rhr[m]["garmin"]]
for m in all_months_with_data:
    vals = monthly_rhr[m]["fitbit"] + monthly_rhr[m]["garmin"]
    if vals:
        rolling_3m.append((m, statistics.median(vals)))
for i in range(3, len(rolling_3m) - 3):
    prev_3 = statistics.mean([rolling_3m[j][1] for j in range(i-3, i)])
    next_3 = statistics.mean([rolling_3m[j][1] for j in range(i, i+3)])
    delta = next_3 - prev_3
    if abs(delta) >= 3:
        inflections.append((rolling_3m[i][0], delta, prev_3, next_3))

# =====================================================================
# 2) Year-over-year typical daily HR curve
# =====================================================================
# For each year-month, bucket per-minute HR into hours, compute median
# Combine Fitbit minute-level + Garmin per-hour (from earlier extracts)

year_hour_hr = defaultdict(lambda: defaultdict(list))  # year -> hour -> list of HR values

# Fitbit per-minute (downsampled)
print("Loading Fitbit minute HR by year/hour...")
for r in fcur.execute("""
    SELECT substr(timestamp_utc, 1, 4), substr(timestamp_utc, 12, 2), hr_bpm
    FROM fitbit_heart_rate_minute
    WHERE hr_bpm IS NOT NULL AND hr_bpm BETWEEN 30 AND 220
"""):
    yr, hr_str, hr = r
    if not yr or not hr_str: continue
    try:
        year_hour_hr[yr][int(hr_str)].append(hr)
    except Exception:
        continue

# Garmin heart_rate raw_json — extract per-hour from raw data
print("Loading Garmin intra-day HR by year/hour...")
for r in gcur.execute("SELECT calendar_date, raw_json FROM heart_rate WHERE raw_json IS NOT NULL"):
    cd, raw = r
    yr = cd[:4]
    try:
        j = json.loads(raw)
        arr = j.get("heartRateValues") or []
        for pair in arr:
            try:
                ts_ms, val = pair[0], pair[1]
                if val is None or val < 30 or val > 220: continue
                dt = datetime.fromtimestamp(ts_ms / 1000)
                year_hour_hr[yr][dt.hour].append(val)
            except Exception:
                continue
    except Exception:
        continue

# =====================================================================
# 3) Awakening HR pattern evolution
# =====================================================================
# For each year, compute 4 AM (nadir) → 9 AM (post-wake) median rise
year_awakening = {}
for yr in sorted(year_hour_hr.keys()):
    early = year_hour_hr[yr].get(4, [])
    nine_am = year_hour_hr[yr].get(9, [])
    if len(early) >= 100 and len(nine_am) >= 100:
        year_awakening[yr] = {
            "nadir_4am": statistics.median(early),
            "morning_9am": statistics.median(nine_am),
            "rise": statistics.median(nine_am) - statistics.median(early),
        }

# =====================================================================
# 4) Evening HR (sympathetic load) evolution
# =====================================================================
year_evening = {}
for yr in sorted(year_hour_hr.keys()):
    early = year_hour_hr[yr].get(4, [])
    eve = year_hour_hr[yr].get(20, [])  # 8 PM
    if len(early) >= 100 and len(eve) >= 100:
        year_evening[yr] = {
            "nadir": statistics.median(early),
            "eve_8pm": statistics.median(eve),
            "elevation": statistics.median(eve) - statistics.median(early),
        }

# =====================================================================
# 5) Weight trajectory
# =====================================================================
weight_by_month = defaultdict(list)
for r in fcur.execute("SELECT substr(timestamp,1,7), weight_kg FROM fitbit_weight"):
    if r[0] and r[1]:
        weight_by_month[r[0]].append(r[1])
for r in gcur.execute("SELECT substr(calendar_date,1,7), weight FROM weight WHERE weight IS NOT NULL"):
    if r[0] and r[1]:
        # Garmin stores weight in grams; convert to kg
        weight_by_month[r[0]].append(r[1] / 1000.0)

# =====================================================================
# WRITE REPORT
# =====================================================================

L = []
L.append("# Long-term HR + RHR Trajectory (7 years)")
L.append("")
L.append("Source: 5 years of Fitbit (Aug 2019 → Aug 2024) + 21 months Garmin (Aug 2024 → May 2026).")
L.append("Gap: ~13 days around the device switch in Aug 2024. **Nearly continuous 7-year dataset.**")
L.append("")

L.append("## 1. Resting HR (RHR) trajectory — monthly median")
L.append("")
L.append("RHR measured during sleep (Fitbit's `sleep_score.resting_heart_rate` and Garmin's `daily_summary.resting_heart_rate`).")
L.append("Different sensors → modest absolute offset between eras. Watch the TREND within each era.")
L.append("")
L.append("| Month | Fitbit RHR | Garmin RHR | Days (F/G) |")
L.append("|---|---:|---:|---:|")
for m in months_sorted:
    fb = monthly_rhr[m]["fitbit"]
    gr = monthly_rhr[m]["garmin"]
    if not fb and not gr: continue
    f_med = f"{med(fb):.0f}" if fb else "-"
    g_med = f"{med(gr):.0f}" if gr else "-"
    L.append(f"| {m} | {f_med} | {g_med} | {len(fb)}/{len(gr)} |")
L.append("")

# Range stats per era
fitbit_all_rhr = []
for m, v in monthly_rhr.items():
    fitbit_all_rhr.extend(v["fitbit"])
garmin_all_rhr = []
for m, v in monthly_rhr.items():
    garmin_all_rhr.extend(v["garmin"])
if fitbit_all_rhr:
    L.append(f"**Fitbit era (2019-2024):** median RHR {statistics.median(fitbit_all_rhr):.0f}, range {min(fitbit_all_rhr)}–{max(fitbit_all_rhr)} bpm. n={len(fitbit_all_rhr)} nights")
if garmin_all_rhr:
    L.append(f"**Garmin era (2025-2026):** median RHR {statistics.median(garmin_all_rhr):.0f}, range {min(garmin_all_rhr)}–{max(garmin_all_rhr)} bpm. n={len(garmin_all_rhr)} nights")
if fitbit_all_rhr and garmin_all_rhr:
    delta = statistics.median(garmin_all_rhr) - statistics.median(fitbit_all_rhr)
    L.append(f"**Cross-era delta:** Garmin median is {delta:+.0f} bpm vs Fitbit. Could be (a) real fitness change over 15-month gap, (b) sensor offset, or (c) both.")
L.append("")

L.append("## 2. Structural inflection points (≥3 bpm shift, 3-month rolling)")
L.append("")
if inflections:
    L.append("| Month | Δ (next-3m vs prev-3m) | Prev avg | New avg | Direction |")
    L.append("|---|---:|---:|---:|---|")
    for m, d, p, n in inflections:
        direction = "**FITNESS GAIN** (RHR drop)" if d < 0 else "**STRESS / LOSS** (RHR rise)"
        L.append(f"| {m} | {d:+.1f} | {p:.1f} | {n:.1f} | {direction} |")
    L.append("")
    L.append("Use these as candidate moments to correlate with life events (training starts, illness, stress periods, device changes).")
else:
    L.append("No structural shifts ≥3 bpm detected. RHR has been remarkably stable.")
L.append("")

L.append("## 3. Year-over-year typical day curve (median HR by hour)")
L.append("")
L.append("Across all days in each year. Watch how the SHAPE evolves: did the morning rise sharpen? Evening elevation grow?")
L.append("")
# Header
years_sorted = sorted([y for y in year_hour_hr.keys() if any(year_hour_hr[y].get(h) for h in range(24))])
L.append("| Hour | " + " | ".join(years_sorted) + " |")
L.append("|---|" + "---:|" * len(years_sorted))
for h in range(0, 24):
    row = [f"{h:02d}:00"]
    for yr in years_sorted:
        vals = year_hour_hr[yr].get(h, [])
        if len(vals) >= 100:
            row.append(f"{statistics.median(vals):.0f}")
        else:
            row.append("-")
    L.append("| " + " | ".join(row) + " |")
L.append("")

L.append("## 4. Awakening pattern evolution (4 AM nadir → 9 AM)")
L.append("")
L.append("Has your morning HR rise changed over the years?")
L.append("")
L.append("| Year | 4 AM nadir | 9 AM med | Rise |")
L.append("|---|---:|---:|---:|")
for yr in sorted(year_awakening.keys()):
    d = year_awakening[yr]
    L.append(f"| {yr} | {d['nadir_4am']:.0f} | {d['morning_9am']:.0f} | {d['rise']:+.0f} bpm |")
L.append("")

L.append("## 5. Evening sympathetic load evolution (4 AM nadir vs 8 PM)")
L.append("")
L.append("How elevated is your evening HR vs your true resting baseline? Bigger gap = more sustained sympathetic load through the day.")
L.append("")
L.append("| Year | 4 AM nadir | 8 PM med | Elevation |")
L.append("|---|---:|---:|---:|")
for yr in sorted(year_evening.keys()):
    d = year_evening[yr]
    L.append(f"| {yr} | {d['nadir']:.0f} | {d['eve_8pm']:.0f} | +{d['elevation']:.0f} bpm |")
L.append("")
L.append("**Evening HR elevation reflects daily sympathetic load.** Track this as a baseline; reductions over time indicate improved autonomic recovery.")
L.append("")

L.append("## 6. Weight trajectory (monthly avg)")
L.append("")
if weight_by_month:
    L.append("| Month | Weight (kg) | n entries |")
    L.append("|---|---:|---:|")
    weight_months = sorted(weight_by_month.keys())
    # Sample one per ~3 months to keep table readable
    last_shown = None
    for m in weight_months:
        if last_shown and (datetime.strptime(m, "%Y-%m") - datetime.strptime(last_shown, "%Y-%m")).days < 60:
            continue
        vals = weight_by_month[m]
        L.append(f"| {m} | {statistics.median(vals):.1f} | {len(vals)} |")
        last_shown = m
    L.append("")
    all_weights = []
    for vals in weight_by_month.values():
        all_weights.extend(vals)
    if all_weights:
        L.append(f"**All-time:** {len(all_weights)} weigh-ins, range {min(all_weights):.1f} – {max(all_weights):.1f} kg, median {statistics.median(all_weights):.1f} kg")
        recent = []
        for m in sorted(weight_by_month.keys())[-6:]:
            recent.extend(weight_by_month[m])
        if recent:
            L.append(f"**Last 6 months:** median {statistics.median(recent):.1f} kg ({statistics.median(recent) * 2.20462:.1f} lb)")
    L.append("")

L.append("## 7. Caveats")
L.append("")
L.append("- Fitbit and Garmin use different optical HR sensors with their own algorithms. Absolute HR readings can differ ~3-7 bpm at the same true HR. Trend WITHIN each era is meaningful; cross-era comparisons should account for sensor offset.")
L.append("- The 15-month gap (Aug 2024 → Nov 2025) limits some longitudinal continuity. RHR jumps between eras could be fitness change, sensor change, or both.")
L.append("- Fitbit's 'resting_heart_rate' from sleep_score is computed during sleep; Garmin's `daily_summary.resting_heart_rate` is similar but their exact methodologies differ.")
L.append("")
L.append("## Open follow-ups")
L.append("- Cross-reference RHR drops with running training start dates (when did structured training begin? Should appear as a downward shift in the inflection table).")
L.append("- Apply the SRI algorithm across the full 5+ years of Fitbit sleep_score data (we currently only have it on Garmin data). Find ALL high-regularity periods.")
L.append("- Build a unified 'wellness portrait' that joins Fitbit pre-Nov-2024 with Garmin post-Nov-2025 for analyses that span both eras.")

with open(OUT_MD, "w", encoding="utf-8") as f:
    f.write("\n".join(L))

print(f"Wrote {OUT_MD}")
print()
print("Summary:")
if fitbit_all_rhr:
    print(f"  Fitbit era RHR median: {statistics.median(fitbit_all_rhr):.1f}")
if garmin_all_rhr:
    print(f"  Garmin era RHR median: {statistics.median(garmin_all_rhr):.1f}")
print(f"  Inflection points detected: {len(inflections)}")
print(f"  Years with HR curve data: {len(years_sorted)}")
