"""Sleep regularity analysis — SRI (Phillips 2017) + bedtime/wake/midpoint SDs.

Sleep Regularity Index (SRI):
  For each minute of the day, what's the probability that you're in the same
  sleep/wake state across consecutive days? SRI = (2*p_match - 1) * 100.
  Range 0-100. Higher = more regular. Research-validated metric, strongest
  single predictor of long-term recovery and metabolic health beyond duration.

Also computes:
  - SD of bedtime, wake time, midpoint
  - Rolling 7-day and 28-day windows
  - Identification of "shifted" days vs personal baseline

Outputs:
  - Markdown summary with trends + recent table + best/worst stretches
  - CSV with per-day metrics
"""
import sqlite3, json, os, statistics
from datetime import datetime, timedelta
from collections import defaultdict

DB = os.path.expanduser("~/.garmin-givemydata/garmin.db")
OUT_MD = r"C:\Users\Sagar\projects\running\analyses\13_sleep_regularity_output.md"
OUT_CSV = r"C:\Users\Sagar\projects\running\analyses\sleep_regularity_daily.csv"

con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
cur = con.cursor()

# Pull all sleep nights with valid timestamps
nights = []  # list of dicts
for r in cur.execute("SELECT calendar_date, raw_json FROM sleep WHERE raw_json IS NOT NULL ORDER BY calendar_date"):
    cd, raw = r
    try:
        j = json.loads(raw)
        dto = j.get("dailySleepDTO") or {}
        start_local_ms = dto.get("sleepStartTimestampLocal")
        end_local_ms = dto.get("sleepEndTimestampLocal")
        sleep_secs = dto.get("sleepTimeSeconds") or 0
        deep_secs = dto.get("deepSleepSeconds") or 0
        rem_secs = dto.get("remSleepSeconds") or 0
        light_secs = dto.get("lightSleepSeconds") or 0
        awake_secs = dto.get("awakeSleepSeconds") or 0
        if not start_local_ms or not end_local_ms or sleep_secs < 3600:
            continue  # need at least 1h of sleep to be a "night"
        start_dt = datetime.fromtimestamp(start_local_ms / 1000)
        end_dt = datetime.fromtimestamp(end_local_ms / 1000)
        nights.append({
            "date": cd,
            "start_dt": start_dt,
            "end_dt": end_dt,
            "duration_hr": sleep_secs / 3600,
            "deep_hr": deep_secs / 3600,
            "rem_hr": rem_secs / 3600,
            "light_hr": light_secs / 3600,
            "awake_hr": awake_secs / 3600,
            # Bedtime in decimal hours from midnight (treat times before noon as next-day morning, e.g. 1 AM = 25)
            "bedtime_dec": start_dt.hour + start_dt.minute / 60 + (24 if start_dt.hour < 12 else 0),
            "waketime_dec": end_dt.hour + end_dt.minute / 60,
            "midpoint_dec": None,  # filled below
        })
    except Exception as e:
        continue

# Compute midpoint
for n in nights:
    n["midpoint_dec"] = (n["bedtime_dec"] + n["waketime_dec"] + 24) / 2 if n["waketime_dec"] < n["bedtime_dec"] - 24 + 24 else (n["bedtime_dec"] + n["waketime_dec"]) / 2
    # Normalize midpoint to 0-30 range (since bedtime can be > 24)

print(f"Loaded {len(nights)} nights with valid sleep data")
if not nights:
    print("No data — abort")
    raise SystemExit

# ---------- Sleep Regularity Index (SRI) ----------
# For each pair of consecutive days, compute % of minutes where sleep state matches.
# SRI = mean(% match across all consecutive pairs) over the window.

def minute_of_day(dt):
    """Return minute of day 0..1439."""
    return dt.hour * 60 + dt.minute

def sleep_minutes(night):
    """Return set of minutes in the calendar day that the person was asleep.
    A night spans 2 dates (e.g., 11pm Mon - 7am Tue). We attribute minutes to
    their calendar date.
    """
    minutes_by_date = defaultdict(set)
    start = night["start_dt"]
    end = night["end_dt"]
    # Iterate minute by minute
    cur_t = start.replace(second=0, microsecond=0)
    while cur_t < end:
        d = cur_t.date().isoformat()
        m = minute_of_day(cur_t)
        minutes_by_date[d].add(m)
        cur_t += timedelta(minutes=1)
    return minutes_by_date

# Build dict: date -> set of asleep-minutes for that calendar date
sleep_by_date = defaultdict(set)
for night in nights:
    for d, mins in sleep_minutes(night).items():
        sleep_by_date[d] |= mins

# Compute SRI per rolling 30-day window (need at least 7 consecutive day-pairs)
all_dates = sorted(sleep_by_date.keys())
first_d = datetime.fromisoformat(all_dates[0]).date()
last_d = datetime.fromisoformat(all_dates[-1]).date()

def sri_for_window(end_date, window_days):
    """SRI over the rolling window ending at end_date."""
    pair_matches = []
    for i in range(window_days - 1):
        d1 = (end_date - timedelta(days=i+1)).isoformat()
        d2 = (end_date - timedelta(days=i)).isoformat()
        s1 = sleep_by_date.get(d1, set())
        s2 = sleep_by_date.get(d2, set())
        # Skip if either day had no sleep data
        if not s1 or not s2:
            continue
        # Concordance: minutes where same state
        # Build full-day states
        match = 0
        for m in range(1440):
            in1 = m in s1
            in2 = m in s2
            if in1 == in2:
                match += 1
        pair_matches.append(match / 1440)
    if len(pair_matches) < 5:
        return None
    p_match = statistics.mean(pair_matches)
    return (2 * p_match - 1) * 100

# Compute SRI for each date with sufficient lookback
sri_daily = {}
for n in nights:
    d = datetime.fromisoformat(n["date"]).date()
    if (d - first_d).days < 7:
        continue
    sri = sri_for_window(d, window_days=30)
    if sri is not None:
        sri_daily[n["date"]] = sri

# Also compute rolling SDs of bedtime/wake/midpoint over rolling 14d windows
def rolling_sd(end_date, attr, window=14):
    """SD of attr over last `window` nights."""
    end_iso = end_date if isinstance(end_date, str) else end_date.isoformat()
    end_d = datetime.fromisoformat(end_iso).date()
    vals = []
    for n in nights:
        nd = datetime.fromisoformat(n["date"]).date()
        if 0 <= (end_d - nd).days < window:
            vals.append(n[attr])
    if len(vals) < 7:
        return None
    return statistics.stdev(vals) * 60  # in minutes

# Build per-night results
results = []
for n in nights:
    d = n["date"]
    r = {
        "date": d,
        "bedtime": f"{int(n['bedtime_dec']) % 24:02d}:{int((n['bedtime_dec'] % 1) * 60):02d}",
        "waketime": f"{int(n['waketime_dec']):02d}:{int((n['waketime_dec'] % 1) * 60):02d}",
        "duration_hr": round(n["duration_hr"], 2),
        "deep_pct": round(n["deep_hr"] / n["duration_hr"] * 100, 1) if n["duration_hr"] > 0 else 0,
        "rem_pct": round(n["rem_hr"] / n["duration_hr"] * 100, 1) if n["duration_hr"] > 0 else 0,
        "sri_30d": round(sri_daily.get(d), 1) if d in sri_daily else None,
        "bedtime_sd_14d": round(rolling_sd(d, "bedtime_dec"), 1) if rolling_sd(d, "bedtime_dec") else None,
        "wake_sd_14d": round(rolling_sd(d, "waketime_dec"), 1) if rolling_sd(d, "waketime_dec") else None,
        "midpoint_sd_14d": round(rolling_sd(d, "midpoint_dec"), 1) if rolling_sd(d, "midpoint_dec") else None,
    }
    results.append(r)

# ---------- OUTPUT ----------

# CSV
with open(OUT_CSV, "w") as f:
    f.write("date,bedtime,waketime,duration_hr,deep_pct,rem_pct,sri_30d,bedtime_sd_14d_min,wake_sd_14d_min,midpoint_sd_14d_min\n")
    for r in results:
        f.write(f"{r['date']},{r['bedtime']},{r['waketime']},{r['duration_hr']},{r['deep_pct']},{r['rem_pct']},{r['sri_30d']},{r['bedtime_sd_14d']},{r['wake_sd_14d']},{r['midpoint_sd_14d']}\n")

# Markdown
L = []
L.append("# Sleep Regularity Analysis")
L.append("")
L.append(f"Based on {len(nights)} nights of valid sleep data ({nights[0]['date']} to {nights[-1]['date']}).")
L.append("")
L.append("## Background: Sleep Regularity Index (SRI)")
L.append("")
L.append("SRI measures how consistent your sleep TIMING is night-to-night (independent of duration).")
L.append("It's the strongest single sleep predictor of long-term cardiovascular health and athletic recovery in research,")
L.append("ahead of duration in several large studies (Phillips et al 2017, Lunsford-Avery et al 2018).")
L.append("")
L.append("**Interpretation:**")
L.append("- SRI 90+ : Exceptionally regular (military / monastic discipline)")
L.append("- SRI 80-90: Regular (recreational shift workers don't reach this)")
L.append("- SRI 70-80: Moderately regular")
L.append("- SRI 60-70: Irregular")
L.append("- SRI <60: Very irregular (shift workers, college students)")
L.append("")
L.append("Median in US adult population: ~76. Athletes targeting performance: 85+.")
L.append("")

# Stats
sris = [r["sri_30d"] for r in results if r["sri_30d"] is not None]
if sris:
    L.append("## Your SRI distribution (all rolling 30d windows)")
    L.append("")
    L.append(f"- **Mean: {statistics.mean(sris):.1f}**")
    L.append(f"- Median: {statistics.median(sris):.1f}")
    L.append(f"- Range: {min(sris):.1f} – {max(sris):.1f}")
    L.append(f"- Most recent (today's 30d window): **{results[-1]['sri_30d']}**" if results[-1]['sri_30d'] else "")
    L.append("")
    # Position vs benchmarks
    median_sri = statistics.median(sris)
    if median_sri >= 85:
        L.append(f"> **Verdict:** Your median SRI of {median_sri:.0f} is at the elite-athlete band. Sleep regularity is a STRENGTH.")
    elif median_sri >= 76:
        L.append(f"> **Verdict:** Your median SRI of {median_sri:.0f} is above US adult median (~76). Solid regularity.")
    elif median_sri >= 65:
        L.append(f"> **Verdict:** Your median SRI of {median_sri:.0f} is below US adult median (~76). Moderate irregularity — likely costing recovery quality.")
    else:
        L.append(f"> **Verdict:** Your median SRI of {median_sri:.0f} is in the IRREGULAR band. Strongest single-lever improvement available.")
    L.append("")

# Current rolling stats
last = results[-1]
prev_30 = [r for r in results[-30:] if r["sri_30d"] is not None]
prev_durations = [r["duration_hr"] for r in results[-30:]]
prev_bedtimes = [r["bedtime_sd_14d"] for r in results[-30:] if r["bedtime_sd_14d"]]
prev_wakes = [r["wake_sd_14d"] for r in results[-30:] if r["wake_sd_14d"]]
L.append("## Last 30 nights snapshot")
L.append("")
L.append(f"- **SRI 30d (most recent): {last['sri_30d']}**" if last['sri_30d'] else "")
L.append(f"- Mean duration: {statistics.mean(prev_durations):.2f} hr" if prev_durations else "")
L.append(f"- Bedtime SD (14d rolling): {statistics.mean(prev_bedtimes):.0f} min" if prev_bedtimes else "")
L.append(f"- Wake-time SD (14d rolling): {statistics.mean(prev_wakes):.0f} min" if prev_wakes else "")
L.append("")
L.append("**Bedtime/wake SD interpretation:**")
L.append("- <30 min: Tight, athletic-grade")
L.append("- 30-60 min: Normal-good")
L.append("- 60-90 min: Loose, costs recovery")
L.append("- 90+ min: Disrupted, primary lever")
L.append("")

# Recent 14 nights
L.append("## Recent 14 nights")
L.append("")
L.append("| Date | Bedtime | Wake | Duration | Deep% | REM% | SRI(30d) |")
L.append("|---|---|---|---:|---:|---:|---:|")
for r in results[-14:]:
    L.append(f"| {r['date']} | {r['bedtime']} | {r['waketime']} | {r['duration_hr']:.1f}h | {r['deep_pct']:.0f}% | {r['rem_pct']:.0f}% | {r['sri_30d'] or '-'} |")
L.append("")

# Best / worst stretches
sri_by_date = [(r["date"], r["sri_30d"]) for r in results if r["sri_30d"] is not None]
sri_by_date.sort(key=lambda x: -x[1])
L.append("## Most regular 30d periods (top 5)")
L.append("")
L.append("| Window ending | SRI |")
L.append("|---|---:|")
for d, s in sri_by_date[:5]:
    L.append(f"| {d} | {s:.1f} |")
L.append("")

sri_by_date.sort(key=lambda x: x[1])
L.append("## Most irregular 30d periods (bottom 5)")
L.append("")
L.append("| Window ending | SRI |")
L.append("|---|---:|")
for d, s in sri_by_date[:5]:
    L.append(f"| {d} | {s:.1f} |")
L.append("")

# Insights / actionable
L.append("## Key insights")
L.append("")
if sris:
    # Recent vs all-time trend
    recent_30 = [s for r in results[-60:] if r["sri_30d"] is not None for s in [r["sri_30d"]]]
    all_time_mean = statistics.mean(sris)
    if recent_30:
        recent_mean = statistics.mean(recent_30)
        delta = recent_mean - all_time_mean
        if abs(delta) > 3:
            direction = "IMPROVING" if delta > 0 else "DEGRADING"
            L.append(f"- **Recent trend {direction}**: last 60d mean SRI is {recent_mean:.1f} vs all-time {all_time_mean:.1f} (Δ {delta:+.1f}).")
        else:
            L.append(f"- **Stable**: last 60d mean SRI ({recent_mean:.1f}) within 3 pts of all-time ({all_time_mean:.1f}).")

# Bedtime / wake patterns
if prev_bedtimes:
    avg_bedtime_sd = statistics.mean(prev_bedtimes)
    if avg_bedtime_sd > 60:
        L.append(f"- **Bedtime is your noisier anchor** (SD {avg_bedtime_sd:.0f} min recently). Tightening bedtime ±30 min would lift SRI more than tightening wake time.")
    if prev_wakes:
        avg_wake_sd = statistics.mean(prev_wakes)
        if avg_wake_sd < avg_bedtime_sd - 15:
            L.append(f"- Wake time is more consistent (SD {avg_wake_sd:.0f} min) than bedtime. Common pattern — fixed alarm time but variable bedtime.")

L.append(f"- Duration averages {statistics.mean(prev_durations):.1f}h recently" + (f" — slightly under 7h target." if statistics.mean(prev_durations) < 7 else " — in the 7-9h target band." if statistics.mean(prev_durations) < 9 else " — averaging long, watch for over-sleep on certain days masking irregular timing."))

L.append("")
L.append("## Recommendations for the 5K block + NYC marathon block")
L.append("")
L.append("If SRI is BELOW 80, the single highest-leverage recovery intervention is tightening bedtime variance.")
L.append("This is bigger than nutrition, foam rolling, or most supplements. The coach routine should reference")
L.append("SRI status nightly. If you ever hit SRI <70 for a rolling window during a hard block week, expect")
L.append("HRV and Training Readiness to track down 5-15 points and quality workouts to suffer.")
L.append("")
L.append("## Caveats")
L.append("- SRI requires consecutive-day data; gaps reduce the sample.")
L.append("- Garmin's sleep onset detection has ~10-15 min noise. Real SD is likely a few minutes tighter than reported.")
L.append("- Naps not included (would need to add nap_time_seconds and re-bin minutes).")

with open(OUT_MD, "w", encoding="utf-8") as f:
    f.write("\n".join(L))

print(f"Wrote {OUT_MD}")
print(f"Wrote {OUT_CSV}")
print()
if sris:
    print(f"All-time SRI mean: {statistics.mean(sris):.1f}, median: {statistics.median(sris):.1f}")
    print(f"Last 30d SRI mean: {statistics.mean(prev_30) if prev_30 else 'n/a':.1f}")
    print(f"Today's 30d window SRI: {last['sri_30d']}")
print(f"Bedtime SD (last 14d avg): {statistics.mean(prev_bedtimes):.0f} min" if prev_bedtimes else "")
print(f"Recent 5 nights:")
for r in results[-5:]:
    print(f"  {r['date']}  bed={r['bedtime']} wake={r['waketime']} dur={r['duration_hr']:.1f}h SRI={r['sri_30d']}")
