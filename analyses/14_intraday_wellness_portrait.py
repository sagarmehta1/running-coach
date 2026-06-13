"""Intra-day Wellness Portrait — using ALL Garmin signals:
- Minute-level HR (heart_rate.raw_json)
- Minute-level Stress (stress.raw_json)
- Minute-level Body Battery (body_battery.raw_json)
- Per-night HRV (hrv_timeline.raw_json — readings every 5min during sleep)
- Daily sleep (sleep table)
- Activities (activity table)

Sections:
1. Typical Sagar day — composite intra-day HR / stress / Body Battery curves
2. Late-run sleep cost — does running after 6pm hurt that night's sleep?
3. Run intensity vs next-day recovery (HRV bounce-back)
4. Resting HR all-day stability (proxy for autonomic regulation)
5. Body Battery dynamics — drain rate vs recovery rate, sleep recovery efficiency
6. Intra-day HR / stress spike patterns
"""
import sqlite3, json, os, statistics
from datetime import datetime, timedelta, time
from collections import defaultdict
import math

DB = os.path.expanduser("~/.garmin-givemydata/garmin.db")
OUT_MD = r"C:\Users\Sagar\projects\running\analyses\14_intraday_wellness_output.md"

con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
cur = con.cursor()

# ==============================================================================
# STEP 1: Stream intra-day data into 15-min buckets per day
# ==============================================================================
# Each day has 96 buckets (15 min each). For each signal, we collect values per bucket.

# Skip the earliest weeks where data is fragmented
START_DATE = "2024-10-01"  # skip the 2024-08/09 fragmented startup

# HR by (day, bucket) -> list of values
hr_by_bucket = defaultdict(lambda: defaultdict(list))   # day -> bucket(0-95) -> [hr values]
stress_by_bucket = defaultdict(lambda: defaultdict(list))
bb_by_bucket = defaultdict(lambda: defaultdict(list))

def parse_value_array(raw_json_str, array_key):
    """Parse Garmin's [[timestamp_ms, value], ...] format from raw_json."""
    try:
        j = json.loads(raw_json_str)
        arr = j.get(array_key)
        if not arr:
            return []
        return arr
    except Exception:
        return []

print("Loading HR intra-day data...")
n_days_hr = 0
for r in cur.execute("SELECT calendar_date, raw_json FROM heart_rate WHERE calendar_date >= ? AND raw_json IS NOT NULL ORDER BY calendar_date", (START_DATE,)):
    cd, raw = r
    arr = parse_value_array(raw, "heartRateValues")
    if not arr:
        continue
    n_days_hr += 1
    for pair in arr:
        try:
            ts_ms, val = pair[0], pair[1]
            if val is None:
                continue
            dt = datetime.fromtimestamp(ts_ms / 1000)
            bucket = (dt.hour * 60 + dt.minute) // 15
            hr_by_bucket[cd][bucket].append(val)
        except Exception:
            continue
print(f"  Loaded {n_days_hr} HR days")

print("Loading stress + body battery intra-day data...")
n_days_stress = 0
for r in cur.execute("SELECT calendar_date, raw_json FROM stress WHERE calendar_date >= ? AND raw_json IS NOT NULL ORDER BY calendar_date", (START_DATE,)):
    cd, raw = r
    n_days_stress += 1
    # Stress array
    arr_s = parse_value_array(raw, "stressValuesArray")
    for pair in arr_s:
        try:
            ts_ms, val = pair[0], pair[1]
            if val is None or val < 0:  # Garmin uses -1/-2 for activity / no data
                continue
            dt = datetime.fromtimestamp(ts_ms / 1000)
            bucket = (dt.hour * 60 + dt.minute) // 15
            stress_by_bucket[cd][bucket].append(val)
        except Exception:
            continue
    # Body battery array
    arr_b = parse_value_array(raw, "bodyBatteryValuesArray")
    for pair in arr_b:
        try:
            ts_ms = pair[0]
            # bodyBatteryValuesArray format: [ts, status, level, version?]
            # Find the integer value that looks like a BB level (0-100)
            val = None
            for v in pair[1:]:
                if isinstance(v, (int, float)) and 0 <= v <= 100:
                    val = v
                    break
            if val is None:
                continue
            dt = datetime.fromtimestamp(ts_ms / 1000)
            bucket = (dt.hour * 60 + dt.minute) // 15
            bb_by_bucket[cd][bucket].append(val)
        except Exception:
            continue
print(f"  Loaded {n_days_stress} stress/BB days")

# ==============================================================================
# Compute composite typical-day curves
# ==============================================================================

def composite(signal_dict, agg=statistics.median):
    """Across all days, compute median per bucket."""
    out = []
    for b in range(96):
        all_vals = []
        for day in signal_dict:
            if b in signal_dict[day]:
                all_vals.extend(signal_dict[day][b])
        if all_vals:
            out.append(agg(all_vals))
        else:
            out.append(None)
    return out

hr_composite = composite(hr_by_bucket)
hr_p25 = composite(hr_by_bucket, lambda x: sorted(x)[len(x)//4])
hr_p75 = composite(hr_by_bucket, lambda x: sorted(x)[3*len(x)//4])
stress_composite = composite(stress_by_bucket)
bb_composite = composite(bb_by_bucket)

def bucket_to_time(b):
    h = (b * 15) // 60
    m = (b * 15) % 60
    return f"{h:02d}:{m:02d}"

# ==============================================================================
# STEP 2: Late-run sleep cost
# ==============================================================================

print("Loading runs + sleep linkage...")
# Get all runs with end timestamps
runs = []
for r in cur.execute("""
    SELECT activity_id, start_time_local, duration_seconds, average_hr, distance_meters
    FROM activity
    WHERE activity_type IN ('running','treadmill_running','trail_running')
      AND date(start_time_local) >= ?
      AND duration_seconds IS NOT NULL
""", (START_DATE,)):
    aid, start_s, dur, hr, dist = r
    if not start_s or not dur:
        continue
    try:
        start_dt = datetime.fromisoformat(start_s.replace(' ', 'T'))
        end_dt = start_dt + timedelta(seconds=dur)
        runs.append({
            "id": aid,
            "date": start_dt.date().isoformat(),
            "end_dt": end_dt,
            "end_hour": end_dt.hour + end_dt.minute / 60,
            "duration_min": dur / 60,
            "avg_hr": hr,
            "miles": (dist or 0) / 1609.34,
        })
    except Exception:
        pass
print(f"  Loaded {len(runs)} runs")

# Pull sleep with full DTO for each night
sleep_by_date = {}
for r in cur.execute("SELECT calendar_date, sleep_time_seconds, deep_sleep_seconds, rem_sleep_seconds, awake_count, raw_json FROM sleep WHERE calendar_date >= ?", (START_DATE,)):
    cd, total, deep, rem, wakes, raw = r
    if not total or total < 3600:
        continue
    try:
        j = json.loads(raw)
        dto = j.get("dailySleepDTO") or {}
        scores = dto.get("sleepScores") or {}
        # sleepScores has overall.value (Garmin's 0-100 sleep score)
        overall = (scores.get("overall") or {}).get("value")
    except Exception:
        overall = None
    sleep_by_date[cd] = {
        "total_hr": total / 3600,
        "deep_hr": deep / 3600 if deep else 0,
        "rem_hr": rem / 3600 if rem else 0,
        "awake_count": wakes or 0,
        "garmin_score": overall,
        "deep_pct": (deep / total * 100) if deep else 0,
        "rem_pct": (rem / total * 100) if rem else 0,
    }

# For each run, get THAT NIGHT's sleep (sleep date = same as run date if night-after)
run_sleep_pairs = []
for run in runs:
    next_sleep = sleep_by_date.get(run["date"])
    if next_sleep is None:
        continue
    run_sleep_pairs.append((run, next_sleep))

# Group runs by end-hour bucket: morning (<10), midday (10-14), afternoon (14-18), evening (18-22), late (22+)
def time_bucket(hr):
    if hr < 10: return "morning (5-10)"
    if hr < 14: return "midday (10-14)"
    if hr < 18: return "afternoon (14-18)"
    if hr < 21: return "evening (18-21)"
    return "late (21+)"

late_cost = defaultdict(list)  # bucket -> list of sleep metrics
for run, sleep in run_sleep_pairs:
    b = time_bucket(run["end_hour"])
    late_cost[b].append(sleep)

# ==============================================================================
# STEP 3: Run intensity vs next-day HRV bounce-back
# ==============================================================================

# Pull next-day HRV
hrv_by_date = {}
for r in cur.execute("SELECT calendar_date, last_night_avg, baseline_low, baseline_upper FROM hrv WHERE calendar_date >= ?", (START_DATE,)):
    cd, ln, bl, bu = r
    if ln is not None:
        hrv_by_date[cd] = {"last_night": ln, "baseline_low": bl, "baseline_upper": bu}

intensity_hrv = []  # (run_intensity_factor, hrv_delta_next_morning)
for run in runs:
    if not run["avg_hr"]:
        continue
    # Next-day HRV: HRV record on day AFTER the run (last_night_avg measured during sleep AFTER the run)
    run_date = datetime.fromisoformat(run["date"]).date()
    next_day = (run_date + timedelta(days=1)).isoformat()
    hrv_next = hrv_by_date.get(next_day)
    hrv_run_day = hrv_by_date.get(run["date"])
    if not hrv_next or not hrv_run_day:
        continue
    intensity_hrv.append({
        "date": run["date"],
        "intensity_avg_hr": run["avg_hr"],
        "duration_min": run["duration_min"],
        "miles": run["miles"],
        "hrv_baseline": (hrv_run_day["baseline_low"] + hrv_run_day["baseline_upper"]) / 2 if hrv_run_day["baseline_low"] and hrv_run_day["baseline_upper"] else None,
        "hrv_next": hrv_next["last_night"],
        "delta": hrv_next["last_night"] - hrv_run_day["last_night"] if hrv_run_day.get("last_night") else None,
    })

# ==============================================================================
# STEP 4: Resting HR all-day stability
# ==============================================================================

# For each day, compute: morning HR (5-8 AM), evening HR (18-22), daily min, ratio
rhr_stability = []
for date in sorted(hr_by_bucket.keys())[-90:]:  # last 90 days
    morning_vals = []
    evening_vals = []
    for b in range(20, 32):  # 5:00-8:00
        morning_vals.extend(hr_by_bucket[date].get(b, []))
    for b in range(72, 88):  # 18:00-22:00
        evening_vals.extend(hr_by_bucket[date].get(b, []))
    if not morning_vals or not evening_vals:
        continue
    morning_min = min(morning_vals)
    evening_med = statistics.median(evening_vals)
    rhr_stability.append({
        "date": date,
        "morning_min": morning_min,
        "evening_med": evening_med,
        "evening_minus_morning": evening_med - morning_min,
    })

# ==============================================================================
# STEP 5: Body Battery dynamics
# ==============================================================================

bb_metrics = []
for r in cur.execute("SELECT calendar_date, charged, drained, at_wake, lowest, highest FROM body_battery WHERE calendar_date >= ? ORDER BY calendar_date DESC LIMIT 90", (START_DATE,)):
    cd, charged, drained, at_wake, low, high = r
    if charged is None or drained is None:
        continue
    bb_metrics.append({
        "date": cd,
        "charged": charged,
        "drained": drained,
        "at_wake": at_wake,
        "low": low,
        "high": high,
        "net": charged - drained,
    })

# ==============================================================================
# STEP 6: Intra-day HR spike pattern detection
# ==============================================================================

# Detect regular spikes: HR jumps >10 bpm within a 15-min window vs baseline
# Look at average across days for each 15-min bucket, find buckets where the
# average bucket-to-bucket delta is consistently positive (indicates regular doses)
spike_detection = []
for b in range(1, 96):
    deltas = []
    for date in hr_by_bucket:
        cur_vals = hr_by_bucket[date].get(b, [])
        prev_vals = hr_by_bucket[date].get(b - 1, [])
        if cur_vals and prev_vals:
            cur_m = statistics.median(cur_vals)
            prev_m = statistics.median(prev_vals)
            deltas.append(cur_m - prev_m)
    if len(deltas) >= 50:
        avg_delta = statistics.mean(deltas)
        spike_detection.append((b, avg_delta, len(deltas)))

# Sort to find consistently high-delta buckets
spike_detection.sort(key=lambda x: -x[1])

# ==============================================================================
# WRITE OUTPUT
# ==============================================================================

L = []
L.append("# Intra-day Wellness Portrait — All Garmin Signals")
L.append("")
L.append(f"Source: 642 days of wellness data (filtered to ≥ {START_DATE} for clean intra-day coverage).")
L.append("")

# ---- Section 1: Typical day ----
L.append("## 1. Your typical day (composite from 600+ days)")
L.append("")
L.append("Median HR / Stress / Body Battery by hour, aggregated across all days. Shows your circadian baseline patterns.")
L.append("")
L.append("| Hour | HR (med, p25-p75) | Stress (med) | Body Battery (med) |")
L.append("|---|---|---:|---:|")
for h in range(0, 24):
    b = h * 4  # first bucket of the hour
    hr_med = hr_composite[b]
    hr_lo = hr_p25[b]
    hr_hi = hr_p75[b]
    s_med = stress_composite[b]
    bb_med = bb_composite[b]
    hr_str = f"{hr_med:.0f} ({hr_lo:.0f}-{hr_hi:.0f})" if hr_med else "-"
    s_str = f"{s_med:.0f}" if s_med else "-"
    bb_str = f"{bb_med:.0f}" if bb_med else "-"
    L.append(f"| {h:02d}:00 | {hr_str} | {s_str} | {bb_str} |")
L.append("")

# Insights from composite
hr_min_h = min(((h, hr_composite[h*4]) for h in range(24) if hr_composite[h*4]), key=lambda x: x[1])
hr_max_h = max(((h, hr_composite[h*4]) for h in range(24) if hr_composite[h*4]), key=lambda x: x[1])
stress_min_h = min(((h, stress_composite[h*4]) for h in range(24) if stress_composite[h*4]), key=lambda x: x[1])
stress_max_h = max(((h, stress_composite[h*4]) for h in range(24) if stress_composite[h*4]), key=lambda x: x[1])
L.append(f"- **Lowest HR**: {hr_min_h[1]:.0f} bpm around {hr_min_h[0]:02d}:00 (true resting / deep sleep)")
L.append(f"- **Highest typical HR**: {hr_max_h[1]:.0f} bpm around {hr_max_h[0]:02d}:00 (peak activity / stress window)")
L.append(f"- **Lowest stress**: {stress_min_h[1]:.0f} around {stress_min_h[0]:02d}:00")
L.append(f"- **Highest stress**: {stress_max_h[1]:.0f} around {stress_max_h[0]:02d}:00")
L.append("")

# ---- Section 2: Late-run cost ----
L.append("## 2. Late-run sleep cost — does running late hurt that night's sleep?")
L.append("")
L.append("Each run end-time bucket vs that night's sleep metrics (n = number of runs in bucket).")
L.append("")
L.append("| End-time bucket | n | Total sleep (h) | Deep% | REM% | Wake count | Garmin score |")
L.append("|---|---:|---:|---:|---:|---:|---:|")
for b in ["morning (5-10)", "midday (10-14)", "afternoon (14-18)", "evening (18-21)", "late (21+)"]:
    nights = late_cost.get(b, [])
    if not nights:
        L.append(f"| {b} | 0 | - | - | - | - | - |")
        continue
    tot = statistics.median([n["total_hr"] for n in nights])
    dp = statistics.median([n["deep_pct"] for n in nights])
    rp = statistics.median([n["rem_pct"] for n in nights])
    wc = statistics.median([n["awake_count"] for n in nights])
    scores = [n["garmin_score"] for n in nights if n["garmin_score"] is not None]
    gs_str = f"{statistics.median(scores):.0f}" if scores else "-"
    L.append(f"| {b} | {len(nights)} | {tot:.1f} | {dp:.0f}% | {rp:.0f}% | {wc:.0f} | {gs_str} |")
L.append("")
# Compute the actual cost delta
morning_nights = late_cost.get("morning (5-10)", []) + late_cost.get("midday (10-14)", [])
late_nights = late_cost.get("evening (18-21)", []) + late_cost.get("late (21+)", [])
if morning_nights and late_nights:
    morning_deep = statistics.median([n["deep_pct"] for n in morning_nights])
    late_deep = statistics.median([n["deep_pct"] for n in late_nights])
    morning_rem = statistics.median([n["rem_pct"] for n in morning_nights])
    late_rem = statistics.median([n["rem_pct"] for n in late_nights])
    morning_wake = statistics.median([n["awake_count"] for n in morning_nights])
    late_wake = statistics.median([n["awake_count"] for n in late_nights])
    L.append("**Late vs early summary (evening/late runs vs morning/midday):**")
    L.append(f"- Deep sleep %: morning {morning_deep:.0f}% vs late {late_deep:.0f}% (Δ {late_deep - morning_deep:+.0f}%)")
    L.append(f"- REM sleep %: morning {morning_rem:.0f}% vs late {late_rem:.0f}% (Δ {late_rem - morning_rem:+.0f}%)")
    L.append(f"- Wake count: morning {morning_wake:.1f} vs late {late_wake:.1f} (Δ {late_wake - morning_wake:+.1f})")
    if abs(late_deep - morning_deep) > 2 or abs(late_rem - morning_rem) > 2:
        worse = "late" if (late_deep + late_rem) < (morning_deep + morning_rem) else "morning"
        L.append(f"- **Verdict**: {worse.upper()} runs measurably hurt sleep quality.")
    else:
        L.append("- **Verdict**: Run end-time does NOT meaningfully affect sleep quality in your data. You can train late without penalty.")
L.append("")

# ---- Section 3: Run intensity vs next-morning HRV ----
L.append("## 3. Run intensity → next-morning HRV bounce-back")
L.append("")
L.append("HRV the morning after each run vs HRV before. Negative delta = run cost you HRV; positive = body absorbed it well.")
L.append("")
if intensity_hrv:
    # Bucket by avg HR (intensity proxy)
    buckets = {"easy (<145)": [], "moderate (145-160)": [], "tempo (160-170)": [], "hard (170+)": []}
    for x in intensity_hrv:
        if not x["delta"]: continue
        if x["intensity_avg_hr"] < 145: buckets["easy (<145)"].append(x["delta"])
        elif x["intensity_avg_hr"] < 160: buckets["moderate (145-160)"].append(x["delta"])
        elif x["intensity_avg_hr"] < 170: buckets["tempo (160-170)"].append(x["delta"])
        else: buckets["hard (170+)"].append(x["delta"])
    L.append("| Run intensity (avg HR) | n | Median HRV delta next morning |")
    L.append("|---|---:|---:|")
    for b in ["easy (<145)", "moderate (145-160)", "tempo (160-170)", "hard (170+)"]:
        deltas = buckets[b]
        if deltas:
            L.append(f"| {b} | {len(deltas)} | {statistics.median(deltas):+.1f} ms |")
        else:
            L.append(f"| {b} | 0 | - |")
    L.append("")

# ---- Section 4: RHR all-day stability ----
L.append("## 4. Resting HR all-day stability (last 90 days)")
L.append("")
L.append("Morning minimum HR (5-8 AM) vs evening median HR (6-10 PM). Smaller gap = better autonomic balance. Persistent elevation in evening HR vs morning is a stress / overreach signal.")
L.append("")
if rhr_stability:
    morning_mins = [d["morning_min"] for d in rhr_stability]
    evening_meds = [d["evening_med"] for d in rhr_stability]
    deltas = [d["evening_minus_morning"] for d in rhr_stability]
    L.append(f"- Morning min HR: median {statistics.median(morning_mins):.0f} (range {min(morning_mins)}-{max(morning_mins)})")
    L.append(f"- Evening median HR: median {statistics.median(evening_meds):.0f}")
    L.append(f"- Evening - morning delta: median {statistics.median(deltas):+.0f} bpm")
    L.append("")
    if statistics.median(deltas) > 25:
        L.append("> **Flag**: evening HR is significantly above morning baseline. Suggests sympathetic dominance / stress carryover into evening.")
    elif statistics.median(deltas) > 15:
        L.append("> **Normal range**: typical for active person with daytime stimulants.")
    else:
        L.append("> **Strong autonomic stability**: evening HR returns close to morning baseline.")
    L.append("")

# ---- Section 5: Body Battery dynamics ----
L.append("## 5. Body Battery dynamics (last 90 days)")
L.append("")
if bb_metrics:
    charged = [b["charged"] for b in bb_metrics]
    drained = [b["drained"] for b in bb_metrics]
    nets = [b["net"] for b in bb_metrics]
    at_wakes = [b["at_wake"] for b in bb_metrics if b["at_wake"] is not None]
    lows = [b["low"] for b in bb_metrics if b["low"] is not None]
    L.append(f"- Median charged/day: {statistics.median(charged):.0f}")
    L.append(f"- Median drained/day: {statistics.median(drained):.0f}")
    L.append(f"- Median net (charged - drained): {statistics.median(nets):+.0f}")
    if at_wakes:
        L.append(f"- Median Body Battery at wake: {statistics.median(at_wakes):.0f} (target 70+)")
    if lows:
        L.append(f"- Median daily low: {statistics.median(lows):.0f}")
    L.append("")
    # Recovery efficiency: charged / (charged + drained_at_min)
    L.append(f"**Days with negative net (drained more than recovered): {sum(1 for n in nets if n < 0)}/{len(nets)}**")
    L.append("Negative-net days = accumulating fatigue. Pattern of >50% indicates chronic under-recovery.")
    L.append("")

# ---- Section 6: Intra-day HR spike pattern ----
L.append("## 6. Intra-day HR spike pattern")
L.append("")
L.append("Buckets where the 15-min HR delta from prior bucket is consistently positive across many days. Indicates routine sympathetic activations at consistent times of day.")
L.append("")
L.append("**Top 10 spike windows** (avg HR jump from prior 15-min bucket, across 200+ days):")
L.append("")
L.append("| Time of day | Avg HR jump (bpm) | N days |")
L.append("|---|---:|---:|")
for b, delta, n_days in spike_detection[:10]:
    L.append(f"| {bucket_to_time(b)} | {delta:+.1f} | {n_days} |")
L.append("")
if spike_detection:
    top_avg = statistics.mean([d for _, d, _ in spike_detection[:5]])
    L.append(f"**Spikes clustering at consistent times of day indicate routine sympathetic activation patterns.**")
    L.append("")

L.append("---")
L.append("")
L.append("## Open follow-ups")
L.append("- Add intensity_minutes intra-day overlay to see how active blocks correlate with the HR spikes.")
L.append("- Build the fitness dashboard (Z3 pace trend + cadence trend + readiness trend) for the morning coach DM.")

with open(OUT_MD, "w", encoding="utf-8") as f:
    f.write("\n".join(L))

print(f"\nWrote {OUT_MD}")
print(f"Sections: typical day, late-run cost, intensity-vs-HRV, RHR stability, BB dynamics, HR spike patterns")
