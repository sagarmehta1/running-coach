"""Pull May 23, 2026 run(s) from Garmin DB and analyze HR distribution."""
import sqlite3, os
from collections import defaultdict
from datetime import datetime

DB = os.path.expanduser("~/.garmin-givemydata/garmin.db")
con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
cur = con.cursor()

# Find runs on May 23 2026
runs = cur.execute("""
    SELECT activity_id, activity_name, start_time_local, distance_meters, duration_seconds,
           average_hr, max_hr, average_speed, max_speed, avg_cadence,
           elevation_gain, calories, max_temperature
    FROM activity
    WHERE activity_type IN ('running','treadmill_running','trail_running')
      AND date(start_time_local) = '2026-05-23'
    ORDER BY start_time_local
""").fetchall()

print(f"Found {len(runs)} run(s) on 2026-05-23\n")

for r in runs:
    aid, name, start, dist, dur, ahr, mhr, avg_spd, max_spd, cad, elev, cal, temp = r
    print(f"=== {name or 'Unnamed'} ({aid}) ===")
    print(f"  Start: {start}")
    print(f"  Distance: {dist/1000:.2f} km ({dist/1609.34:.2f} mi)")
    h = int(dur // 3600); m = int((dur % 3600) // 60); s = int(dur % 60)
    print(f"  Duration: {h}:{m:02d}:{s:02d}")
    if avg_spd:
        pace_per_km = 1000 / avg_spd  # m/s -> s/km
        pace_per_mi = pace_per_km * 1.60934
        pm = int(pace_per_mi // 60); ps = int(round(pace_per_mi - pm*60))
        if ps == 60: pm += 1; ps = 0
        pk_m = int(pace_per_km // 60); pk_s = int(round(pace_per_km - pk_m*60))
        if pk_s == 60: pk_m += 1; pk_s = 0
        print(f"  Avg pace: {pm}:{ps:02d}/mi ({pk_m}:{pk_s:02d}/km)")
    print(f"  Avg HR: {ahr}, Max HR: {mhr}")
    print(f"  Cadence: {cad}")
    print(f"  Elevation gain: {elev}m")
    print(f"  Temp: {temp}")
    print(f"  Calories: {cal}")

    # HR distribution from trackpoints
    print(f"\n  --- HR distribution (per-second from trackpoints) ---")
    tps = cur.execute("""
        SELECT timestamp_utc, heart_rate_bpm, distance_m
        FROM activity_trackpoints
        WHERE activity_id = ?
        ORDER BY seq
    """, (aid,)).fetchall()

    def parse_ts(s):
        s = s.rstrip("Z")
        if "." in s: s = s.split(".", 1)[0]
        return datetime.fromisoformat(s).timestamp()

    zone_seconds = defaultdict(float)
    total_s = 0
    prev_t = None
    hr_samples = []
    for ts, hr, d in tps:
        try:
            t = parse_ts(ts)
        except Exception:
            continue
        if hr is None or hr < 60 or hr > 220:
            prev_t = t
            continue
        hr_samples.append(hr)
        if prev_t is not None:
            dt = min(t - prev_t, 10)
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

    for z in ["Z1 (<130)", "Z2a (130-139)", "Z2b (140-149)", "Z3 (150-159)", "Z4 (160-169)", "Z5a (170-179)", "Z5b (180+)"]:
        s = zone_seconds[z]
        pct = s / total_s * 100 if total_s else 0
        mm = int(s // 60); ss = int(s % 60)
        bar = "#" * int(pct // 2)
        print(f"    {z:<18} {mm:>3}:{ss:02d}  {pct:5.1f}%  {bar}")

    # Personalized "junk middle" check using HR 150 cap and 167 LTHR
    easy = sum(zone_seconds[z] for z in zone_seconds if z in ("Z1 (<130)", "Z2a (130-139)", "Z2b (140-149)"))
    junk_152_167 = 0
    # Re-bin at the personalized boundary
    prev_t = None
    custom_easy = custom_junk = custom_hard = 0
    for ts, hr, d in tps:
        try:
            t = parse_ts(ts)
        except Exception:
            continue
        if hr is None or hr < 60 or hr > 220:
            prev_t = t
            continue
        if prev_t is not None:
            dt = min(t - prev_t, 10)
            if dt > 0:
                if hr < 150: custom_easy += dt
                elif hr < 167: custom_junk += dt
                else: custom_hard += dt
        prev_t = t
    cust_total = custom_easy + custom_junk + custom_hard
    if cust_total:
        print(f"\n  --- Personalized polarization (HR cap 150 / LTHR 167) ---")
        print(f"    Easy (<150):    {custom_easy/60:.1f} min ({custom_easy/cust_total*100:.1f}%)")
        print(f"    Junk (150-167): {custom_junk/60:.1f} min ({custom_junk/cust_total*100:.1f}%)")
        print(f"    Hard (167+):    {custom_hard/60:.1f} min ({custom_hard/cust_total*100:.1f}%)")

    # Splits/laps if available
    print(f"\n  --- Splits ---")
    splits = cur.execute("""
        SELECT split_number, distance_meters, duration_seconds, average_hr, average_speed, avg_cadence
        FROM activity_splits
        WHERE activity_id = ?
        ORDER BY split_number
    """, (aid,)).fetchall()
    for sp in splits[:30]:
        idx, sdist, sdur, shr, sspd, scad = sp
        if sspd and sdist:
            ppk = 1000 / sspd
            ppm = ppk * 1.60934
            pm = int(ppm // 60); ps = int(round(ppm - pm*60))
            if ps == 60: pm += 1; ps = 0
            print(f"    Split {idx}: {sdist/1000:.2f}km ({sdist/1609.34:.2f}mi), {sdur:.0f}s, {pm}:{ps:02d}/mi, HR {shr}, cad {scad}")
    print()

con.close()
