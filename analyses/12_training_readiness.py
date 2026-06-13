"""Custom Training Readiness score — replicate Garmin Connect+'s daily score
from the raw wellness data we have locally.

Score formula (0-100):
  35%  HRV vs personal baseline
  25%  Sleep quality (duration + deep+REM%)
  15%  RHR vs personal 30d median
  10%  Stress level (yesterday avg)
  15%  Training load (ACWR sweet spot)

Bands:
  80+   Prime — train hard
  65-79 Good — proceed as planned
  50-64 Maintain — execute but ease cap
  35-49 Caution — consider downgrade
  <35   Recover — easy or rest

Personalized for Sagar:
  - HRV baseline uses his weekly_avg + baseline_low/upper from Garmin
  - RHR baseline = 30d trailing median
  - Sleep target: 7-9h duration, 35%+ deep+REM
  - ACWR sweet spot: 0.8-1.3 (slightly wider to allow normal training)

Note: This is a custom replication, not Garmin's exact formula. Tunable.
"""
import sqlite3, os, json, statistics
from datetime import datetime, timedelta
from collections import OrderedDict

DB = os.path.expanduser("~/.garmin-givemydata/garmin.db")
OUT_MD = r"C:\Users\Sagar\projects\running\analyses\12_training_readiness_output.md"
OUT_CSV = r"C:\Users\Sagar\projects\running\analyses\training_readiness_daily.csv"

con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
cur = con.cursor()

# Pull full available history — need 30d trailing baselines so 30+ extra
days_back = 700
end = datetime.now().date()
start = end - timedelta(days=days_back + 30)

# Build per-day dict of inputs
daily = OrderedDict()
d = start
while d <= end:
    daily[d.isoformat()] = {
        "date": d.isoformat(),
        "hrv": None, "hrv_baseline_low": None, "hrv_baseline_upper": None,
        "sleep_hrs": None, "deep_min": None, "rem_min": None, "light_min": None,
        "awake_min": None, "awake_count": None,
        "rhr": None,
        "stress": None,
        "acute_load": None, "chronic_load": None,
    }
    d += timedelta(days=1)

# HRV (use last_night_avg which is populated; last_night is the single-reading peak and is NULL)
for r in cur.execute("""
    SELECT calendar_date, last_night_avg, baseline_low, baseline_upper
    FROM hrv WHERE calendar_date >= ?
""", (start.isoformat(),)):
    cd, ln, bl, bu = r
    if cd in daily:
        daily[cd]["hrv"] = ln
        daily[cd]["hrv_baseline_low"] = bl
        daily[cd]["hrv_baseline_upper"] = bu

# Sleep
for r in cur.execute("""
    SELECT calendar_date, sleep_time_seconds, deep_sleep_seconds, rem_sleep_seconds,
           light_sleep_seconds, awake_sleep_seconds, awake_count
    FROM sleep WHERE calendar_date >= ?
""", (start.isoformat(),)):
    cd, total, deep, rem, light, awake, wakes = r
    if cd in daily:
        daily[cd]["sleep_hrs"] = total / 3600 if total else None
        daily[cd]["deep_min"] = deep / 60 if deep else None
        daily[cd]["rem_min"] = rem / 60 if rem else None
        daily[cd]["light_min"] = light / 60 if light else None
        daily[cd]["awake_min"] = awake / 60 if awake else None
        daily[cd]["awake_count"] = wakes

# RHR from daily_summary.resting_heart_rate
for r in cur.execute("""
    SELECT calendar_date, resting_heart_rate FROM daily_summary WHERE calendar_date >= ?
""", (start.isoformat(),)):
    if r[0] in daily and r[1]:
        daily[r[0]]["rhr"] = r[1]

# Stress
for r in cur.execute("""
    SELECT calendar_date, avg_stress FROM stress WHERE calendar_date >= ?
""", (start.isoformat(),)):
    if r[0] in daily:
        daily[r[0]]["stress"] = r[1]

# Training load: garmin.db's activity.training_load is empty (sync doesn't extract it).
# Pull from intervals.icu instead (their icu_training_load field is populated).
import urllib.request, base64
# Load intervals.icu credentials from gitignored creds file (KEY=VALUE format):
#   INTERVALS_API_KEY=...
#   INTERVALS_ATHLETE_ID=...
_creds = {}
_creds_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".intervals_credentials")
with open(_creds_path) as _f:
    for _line in _f:
        if "=" in _line:
            _k, _v = _line.strip().split("=", 1)
            _creds[_k] = _v
ATHLETE_ID = _creds["INTERVALS_ATHLETE_ID"]
auth = f"API_KEY:{_creds['INTERVALS_API_KEY']}"
headers = {
    "Authorization": "Basic " + base64.b64encode(auth.encode()).decode(),
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36"
}
act_loads = {}  # date -> sum of loads on that date
url = f"https://intervals.icu/api/v1/athlete/{ATHLETE_ID}/activities?oldest={start.isoformat()}&newest={end.isoformat()}"
req = urllib.request.Request(url, headers=headers)
try:
    with urllib.request.urlopen(req, timeout=30) as resp:
        activities = json.load(resp)
    for a in activities:
        d = (a.get("start_date_local") or "")[:10]
        load = a.get("icu_training_load")
        if d and load is not None and load > 0:
            act_loads[d] = act_loads.get(d, 0) + load
    print(f"Loaded {len(activities)} activities from intervals.icu, {len(act_loads)} days with load")
except Exception as e:
    print(f"WARN: intervals.icu fetch failed ({e}); ACWR component will be None")

for i_date, date_iso in enumerate(daily.keys()):
    # Acute = sum of training_load over last 7 days (including today)
    # Chronic = sum over last 28 days / 4 (per-week equivalent)
    d_obj = datetime.fromisoformat(date_iso).date()
    acute = sum(act_loads.get((d_obj - timedelta(days=k)).isoformat(), 0) for k in range(0, 7))
    chronic_total = sum(act_loads.get((d_obj - timedelta(days=k)).isoformat(), 0) for k in range(0, 28))
    chronic = chronic_total / 4.0 if chronic_total > 0 else 0
    if chronic > 0:
        daily[date_iso]["acute_load"] = acute
        daily[date_iso]["chronic_load"] = chronic


# ---------------- SCORING FUNCTIONS ----------------

def hrv_score(hrv, baseline_low, baseline_upper):
    """0-100. Above baseline_upper = 100. Below baseline_low scales down."""
    if hrv is None or baseline_low is None or baseline_upper is None:
        return None
    if hrv >= baseline_upper:
        return 100
    if hrv >= baseline_low:
        # Linear scale between low and upper: 60-100
        return 60 + 40 * (hrv - baseline_low) / max(1, baseline_upper - baseline_low)
    # Below baseline_low: scale from 60 at baseline_low down to 0 at baseline_low/2
    floor = baseline_low / 2
    if hrv <= floor:
        return 0
    return 60 * (hrv - floor) / (baseline_low - floor)

def sleep_score(sleep_hrs, deep_min, rem_min, light_min, awake_count):
    """0-100. Combination of duration + restorative %."""
    if sleep_hrs is None:
        return None
    # Duration component (60% of sleep score)
    if 7.0 <= sleep_hrs <= 9.0:
        dur_score = 100
    elif 6.5 <= sleep_hrs < 7.0 or 9.0 < sleep_hrs <= 9.5:
        dur_score = 85
    elif 6.0 <= sleep_hrs < 6.5:
        dur_score = 60
    elif 5.5 <= sleep_hrs < 6.0:
        dur_score = 40
    elif sleep_hrs < 5.5:
        dur_score = 20
    else:  # too much sleep (>9.5)
        dur_score = 70

    # Quality component (40% of sleep score) - deep+REM percentage
    qual_score = 70  # default if no breakdown data
    if deep_min is not None and rem_min is not None and light_min is not None:
        total_min = deep_min + rem_min + light_min
        if total_min > 0:
            restorative_pct = (deep_min + rem_min) / total_min * 100
            if restorative_pct >= 35:
                qual_score = 100
            elif restorative_pct >= 30:
                qual_score = 85
            elif restorative_pct >= 25:
                qual_score = 65
            elif restorative_pct >= 20:
                qual_score = 45
            else:
                qual_score = 25
            # Penalty for excessive wake count
            if awake_count is not None and awake_count > 5:
                qual_score *= 0.85

    return 0.6 * dur_score + 0.4 * qual_score

def rhr_score(rhr_today, rhr_baseline):
    """0-100. Compared to 30d median."""
    if rhr_today is None or rhr_baseline is None:
        return None
    delta = rhr_today - rhr_baseline
    if delta <= -2:
        return 100
    elif delta <= 2:
        return 85
    elif delta <= 5:
        return 60
    elif delta <= 8:
        return 35
    else:
        return 10

def stress_score(stress):
    """0-100. Lower stress = better."""
    if stress is None:
        return None
    if stress < 25:
        return 100
    elif stress < 35:
        return 85
    elif stress < 45:
        return 65
    elif stress < 55:
        return 40
    else:
        return 20

def acwr_score(acute, chronic):
    """0-100. Acute:chronic workload ratio sweet spot."""
    if acute is None or chronic is None or chronic < 10:
        return None
    ratio = acute / chronic
    if 0.8 <= ratio <= 1.3:
        return 100
    elif 0.7 <= ratio < 0.8 or 1.3 < ratio <= 1.5:
        return 75
    elif 0.5 <= ratio < 0.7 or 1.5 < ratio <= 1.8:
        return 45
    else:
        return 20


# ---------------- COMPUTE DAILY SCORES ----------------

dates = sorted(daily.keys())
results = OrderedDict()

for i, date in enumerate(dates):
    d = daily[date]
    # Compute 30d trailing RHR baseline
    window_start = max(0, i - 30)
    rhrs = [daily[dates[j]]["rhr"] for j in range(window_start, i)
            if daily[dates[j]]["rhr"] is not None]
    rhr_baseline = statistics.median(rhrs) if len(rhrs) >= 7 else None

    h_score = hrv_score(d["hrv"], d["hrv_baseline_low"], d["hrv_baseline_upper"])
    s_score = sleep_score(d["sleep_hrs"], d["deep_min"], d["rem_min"], d["light_min"], d["awake_count"])
    r_score = rhr_score(d["rhr"], rhr_baseline)
    st_score = stress_score(d["stress"])
    a_score = acwr_score(d["acute_load"], d["chronic_load"])

    # Weighted total (skip None components and re-normalize)
    weights = {"hrv": 0.35, "sleep": 0.25, "rhr": 0.15, "stress": 0.10, "acwr": 0.15}
    components = {"hrv": h_score, "sleep": s_score, "rhr": r_score, "stress": st_score, "acwr": a_score}
    total = 0
    weight_sum = 0
    for k, score in components.items():
        if score is not None:
            total += weights[k] * score
            weight_sum += weights[k]
    final = round(total / weight_sum) if weight_sum >= 0.4 else None

    band = None
    if final is not None:
        if final >= 80: band = "Prime"
        elif final >= 65: band = "Good"
        elif final >= 50: band = "Maintain"
        elif final >= 35: band = "Caution"
        else: band = "Recover"

    results[date] = {
        "date": date,
        "hrv_score": round(h_score) if h_score is not None else None,
        "sleep_score": round(s_score) if s_score is not None else None,
        "rhr_score": round(r_score) if r_score is not None else None,
        "stress_score": round(st_score) if st_score is not None else None,
        "acwr_score": round(a_score) if a_score is not None else None,
        "final": final,
        "band": band,
        # Raw inputs for reference
        "hrv": d["hrv"], "sleep_hrs": d["sleep_hrs"], "rhr": d["rhr"],
        "stress": d["stress"], "acwr": (d["acute_load"]/d["chronic_load"]) if d["acute_load"] and d["chronic_load"] and d["chronic_load"] > 0 else None,
    }


# ---------------- OUTPUT ----------------

# CSV
with open(OUT_CSV, "w") as f:
    f.write("date,final,band,hrv_score,sleep_score,rhr_score,stress_score,acwr_score,hrv,sleep_hrs,rhr,stress,acwr\n")
    for date, r in results.items():
        f.write(f"{date},{r['final']},{r['band']},{r['hrv_score']},{r['sleep_score']},{r['rhr_score']},{r['stress_score']},{r['acwr_score']},{r['hrv']},{r['sleep_hrs']},{r['rhr']},{r['stress']},{r['acwr']}\n")

# Markdown summary
recent = [r for r in list(results.values())[-30:] if r["final"] is not None]
all_scored = [r for r in results.values() if r["final"] is not None]

# Distribution
bands_count = {"Prime": 0, "Good": 0, "Maintain": 0, "Caution": 0, "Recover": 0}
for r in all_scored:
    bands_count[r["band"]] += 1

L = []
L.append("# Training Readiness Score — Custom (replicates Garmin Connect+'s paywalled score)")
L.append("")
L.append(f"Computed from {len(all_scored)} days of wellness data ({all_scored[0]['date']} to {all_scored[-1]['date']} where scoreable).")
L.append("")
L.append("## Formula")
L.append("- 35% HRV (vs personal baseline_low/upper)")
L.append("- 25% Sleep (duration + deep+REM %)")
L.append("- 15% RHR (vs 30d trailing median)")
L.append("- 10% Stress (yesterday avg stress level)")
L.append("- 15% ACWR (acute/chronic load ratio; sweet spot 0.8-1.3)")
L.append("")
L.append("## Bands")
L.append("- **80+ Prime** — train hard, body says go")
L.append("- **65-79 Good** — proceed as planned")
L.append("- **50-64 Maintain** — execute but moderate intensity")
L.append("- **35-49 Caution** — strongly consider downgrade")
L.append("- **<35 Recover** — easy or rest day")
L.append("")
L.append("## Most recent 14 days")
L.append("")
L.append("| Date | Final | Band | HRV | Sleep | RHR | Stress | ACWR |")
L.append("|---|---:|---|---:|---:|---:|---:|---:|")
for r in list(results.values())[-14:]:
    if r["final"] is not None:
        L.append(f"| {r['date']} | **{r['final']}** | {r['band']} | {r['hrv_score']} | {r['sleep_score']} | {r['rhr_score']} | {r['stress_score']} | {r['acwr_score']} |")
    else:
        L.append(f"| {r['date']} | - | (insufficient data) | | | | | |")
L.append("")

# Trend stats
recent_final = [r["final"] for r in recent]
if recent_final:
    L.append(f"## 30-day trends")
    L.append("")
    L.append(f"- Mean Training Readiness (last 30d): **{statistics.mean(recent_final):.0f}**")
    L.append(f"- Median: {statistics.median(recent_final):.0f}")
    L.append(f"- Range: {min(recent_final)} – {max(recent_final)}")
    L.append(f"- Days in Prime band (>=80): {sum(1 for x in recent_final if x >= 80)}/{len(recent_final)}")
    L.append(f"- Days in Caution/Recover (<50): {sum(1 for x in recent_final if x < 50)}/{len(recent_final)}")
    L.append("")

L.append("## All-time band distribution")
L.append("")
L.append("| Band | Days | % |")
L.append("|---|---:|---:|")
total_days = len(all_scored)
for b in ["Prime", "Good", "Maintain", "Caution", "Recover"]:
    n = bands_count[b]
    pct = n / total_days * 100 if total_days else 0
    L.append(f"| {b} | {n} | {pct:.1f}% |")
L.append("")

# Today's readout
today_key = end.isoformat()
if today_key in results and results[today_key]["final"] is not None:
    r = results[today_key]
    L.append(f"## TODAY ({today_key})")
    L.append("")
    L.append(f"**Training Readiness: {r['final']}/100 ({r['band']})**")
    L.append("")
    L.append("Component breakdown:")
    L.append(f"- HRV: {r['hrv_score']}/100 (raw {r['hrv']:.0f}ms)" if r['hrv'] else f"- HRV: {r['hrv_score']}/100")
    L.append(f"- Sleep: {r['sleep_score']}/100 (raw {r['sleep_hrs']:.1f}h)" if r['sleep_hrs'] else f"- Sleep: {r['sleep_score']}/100")
    L.append(f"- RHR: {r['rhr_score']}/100 (raw {r['rhr']} bpm)" if r['rhr'] else f"- RHR: {r['rhr_score']}/100")
    L.append(f"- Stress: {r['stress_score']}/100 (raw {r['stress']:.0f})" if r['stress'] else f"- Stress: {r['stress_score']}/100")
    L.append(f"- ACWR: {r['acwr_score']}/100 (ratio {r['acwr']:.2f})" if r['acwr'] else f"- ACWR: {r['acwr_score']}/100")
    L.append("")
elif today_key in results:
    L.append(f"## TODAY ({today_key})")
    L.append("")
    L.append("Insufficient data to compute today's score (likely sync delay; wellness for today not yet in DB).")
    L.append("")
    # Try yesterday
    yest = (end - timedelta(days=1)).isoformat()
    if yest in results and results[yest]["final"] is not None:
        r = results[yest]
        L.append(f"**Yesterday's Readiness ({yest}): {r['final']}/100 ({r['band']})**")
        L.append("")

L.append("## Caveats")
L.append("")
L.append("- This is a heuristic replication of Garmin's Training Readiness, not the exact formula (which is proprietary).")
L.append("- Component weights are tunable. Current weights favor HRV (35%) which is the strongest single recovery indicator in research.")
L.append("- HRV/RHR baselines reflect current physiological state; no lifestyle corrections applied.")
L.append("- ACWR uses Garmin's acute_load / chronic_load directly; if those are wrong, ACWR component is wrong.")
L.append("- RHR baseline = 30d trailing median; first 30 days of data have no RHR component.")
L.append("- After the LTHR field test on 2026-05-28, we can add an HR-response-to-easy-pace component (decoupling proxy for recovery).")

with open(OUT_MD, "w", encoding="utf-8") as f:
    f.write("\n".join(L))

print(f"Wrote {OUT_MD}")
print(f"Wrote {OUT_CSV}")
print()
print(f"Days scored: {len(all_scored)}")
if recent_final:
    print(f"Recent 30d mean readiness: {statistics.mean(recent_final):.0f}")
    print(f"Recent 30d range: {min(recent_final)}-{max(recent_final)}")
print()
# Print last 5 days
print("Last 5 scored days:")
recent_with_data = [r for r in list(results.values())[-10:] if r["final"] is not None][-5:]
for r in recent_with_data:
    print(f"  {r['date']}: {r['final']} ({r['band']}) — HRV={r['hrv_score']} Sleep={r['sleep_score']} RHR={r['rhr_score']} Stress={r['stress_score']} ACWR={r['acwr_score']}")
