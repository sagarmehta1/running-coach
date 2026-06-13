"""Load Fitbit Google Takeout export into fitbit.db (SQLite).

Maps to tables prefixed with fitbit_ to distinguish from any future API data:
  fitbit_sleep_score                — sleep_score.csv (daily night score + deep min + RHR + restlessness)
  fitbit_hrv_daily                  — daily_heart_rate_variability.csv
  fitbit_readiness_daily            — daily_readiness.csv
  fitbit_stress_score               — Stress Score/Stress Score.csv
  fitbit_weight                     — weight.csv
  fitbit_height                     — height.csv
  fitbit_oxygen_saturation_daily    — daily_oxygen_saturation.csv
  fitbit_respiratory_rate_daily     — daily_respiratory_rate.csv
  fitbit_heart_rate_zones_daily     — daily_heart_rate_zones.csv
  fitbit_sleep_temperature_daily    — daily_sleep_temperature_derivations.csv
  fitbit_vo2max                     — demographic_vo2max.csv
  fitbit_heart_rate_minute          — heart_rate_YYYY-MM.csv glob (downsampled to per-minute median)
  fitbit_steps_daily                — steps_YYYY-MM.csv glob (aggregated to daily total)

USAGE:
  python fitbit_takeout_loader.py              # full load
  python fitbit_takeout_loader.py --skip-hr   # skip the slow heart_rate minute load
"""
import os, sys, csv, sqlite3, glob, statistics
from datetime import datetime
from collections import defaultdict

TAKEOUT = os.path.expanduser("~/.garmin-givemydata/fitbit_takeout/Takeout/Fitbit")
DB_PATH = os.path.expanduser("~/.garmin-givemydata/fitbit.db")

SKIP_HR = "--skip-hr" in sys.argv

# ============================================================
# DB SCHEMA
# ============================================================

def init_schema(con):
    con.executescript("""
    CREATE TABLE IF NOT EXISTS fitbit_sleep_score (
        sleep_log_id TEXT PRIMARY KEY,
        timestamp TEXT,
        calendar_date TEXT,
        overall_score INTEGER,
        composition_score INTEGER,
        revitalization_score INTEGER,
        duration_score INTEGER,
        deep_sleep_min INTEGER,
        resting_heart_rate INTEGER,
        restlessness REAL
    );
    CREATE INDEX IF NOT EXISTS sleep_score_date_idx ON fitbit_sleep_score(calendar_date);

    CREATE TABLE IF NOT EXISTS fitbit_hrv_daily (
        calendar_date TEXT PRIMARY KEY,
        avg_hrv_ms REAL,
        non_rem_hr REAL,
        entropy REAL,
        deep_sleep_rmssd_ms REAL,
        source TEXT
    );

    CREATE TABLE IF NOT EXISTS fitbit_readiness_daily (
        calendar_date TEXT PRIMARY KEY,
        score INTEGER,
        type TEXT,
        readiness_level TEXT,
        sleep_readiness TEXT,
        hrv_readiness TEXT,
        rhr_readiness TEXT,
        source TEXT
    );

    CREATE TABLE IF NOT EXISTS fitbit_stress_score (
        calendar_date TEXT PRIMARY KEY,
        updated_at TEXT,
        score INTEGER,
        sleep_points INTEGER,
        max_sleep_points INTEGER,
        responsiveness_points INTEGER,
        max_responsiveness_points INTEGER,
        exertion_points INTEGER,
        max_exertion_points INTEGER,
        status TEXT,
        calculation_failed INTEGER
    );

    CREATE TABLE IF NOT EXISTS fitbit_weight (
        timestamp TEXT PRIMARY KEY,
        weight_kg REAL,
        source TEXT
    );

    CREATE TABLE IF NOT EXISTS fitbit_height (
        timestamp TEXT PRIMARY KEY,
        height_cm REAL,
        source TEXT
    );

    CREATE TABLE IF NOT EXISTS fitbit_oxygen_saturation_daily (
        calendar_date TEXT PRIMARY KEY,
        avg_spo2 REAL,
        min_spo2 REAL,
        max_spo2 REAL,
        source TEXT
    );

    CREATE TABLE IF NOT EXISTS fitbit_respiratory_rate_daily (
        calendar_date TEXT PRIMARY KEY,
        avg_rate REAL,
        source TEXT
    );

    CREATE TABLE IF NOT EXISTS fitbit_heart_rate_zones_daily (
        calendar_date TEXT PRIMARY KEY,
        below_zones_min REAL,
        fat_burn_min REAL,
        cardio_min REAL,
        peak_min REAL,
        out_of_range_min REAL,
        source TEXT
    );

    CREATE TABLE IF NOT EXISTS fitbit_sleep_temperature_daily (
        calendar_date TEXT PRIMARY KEY,
        temperature_deviation_c REAL,
        source TEXT
    );

    CREATE TABLE IF NOT EXISTS fitbit_vo2max (
        calendar_date TEXT PRIMARY KEY,
        vo2max REAL,
        demographic_vo2max REAL,
        source TEXT
    );

    CREATE TABLE IF NOT EXISTS fitbit_heart_rate_minute (
        timestamp_utc TEXT PRIMARY KEY,
        hr_bpm REAL,
        source TEXT
    );
    CREATE INDEX IF NOT EXISTS fhrm_date_idx ON fitbit_heart_rate_minute(substr(timestamp_utc, 1, 10));

    CREATE TABLE IF NOT EXISTS fitbit_steps_daily (
        calendar_date TEXT PRIMARY KEY,
        steps INTEGER,
        source TEXT
    );

    CREATE TABLE IF NOT EXISTS fitbit_load_log (
        run_time TEXT,
        loader TEXT,
        rows INTEGER,
        date_range TEXT
    );
    """)
    con.commit()

def log_load(con, loader, rows, date_range=""):
    con.execute("INSERT INTO fitbit_load_log VALUES (?, ?, ?, ?)",
                (datetime.now().isoformat(), loader, rows, date_range))
    con.commit()

# ============================================================
# CSV LOADERS
# ============================================================

def parse_ts_date(ts):
    """Extract YYYY-MM-DD from various timestamp formats."""
    if not ts: return None
    return ts.split("T")[0][:10]

def load_sleep_score(con):
    path = os.path.join(TAKEOUT, "Sleep Score", "sleep_score.csv")
    if not os.path.exists(path):
        print("  sleep_score.csv missing")
        return
    n = 0
    with open(path, encoding="utf-8") as f:
        rd = csv.DictReader(f)
        for row in rd:
            try:
                con.execute(
                    "INSERT OR REPLACE INTO fitbit_sleep_score VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (
                        row.get("sleep_log_entry_id"),
                        row.get("timestamp"),
                        parse_ts_date(row.get("timestamp")),
                        int(row["overall_score"]) if row.get("overall_score") else None,
                        int(row["composition_score"]) if row.get("composition_score") else None,
                        int(row["revitalization_score"]) if row.get("revitalization_score") else None,
                        int(row["duration_score"]) if row.get("duration_score") else None,
                        int(row["deep_sleep_in_minutes"]) if row.get("deep_sleep_in_minutes") else None,
                        int(row["resting_heart_rate"]) if row.get("resting_heart_rate") else None,
                        float(row["restlessness"]) if row.get("restlessness") else None,
                    ),
                )
                n += 1
            except Exception as e:
                pass
    con.commit()
    log_load(con, "sleep_score", n)
    print(f"  Sleep Score: {n} nights")

def load_hrv_daily(con):
    path = os.path.join(TAKEOUT, "Physical Activity_GoogleData", "daily_heart_rate_variability.csv")
    if not os.path.exists(path):
        print("  daily_heart_rate_variability.csv missing"); return
    n = 0
    with open(path, encoding="utf-8") as f:
        rd = csv.DictReader(f)
        for row in rd:
            try:
                con.execute(
                    "INSERT OR REPLACE INTO fitbit_hrv_daily VALUES (?,?,?,?,?,?)",
                    (
                        parse_ts_date(row.get("timestamp")),
                        float(row["average heart rate variability milliseconds"]) if row.get("average heart rate variability milliseconds") else None,
                        float(row["non rem heart rate beats per minute"]) if row.get("non rem heart rate beats per minute") else None,
                        float(row["entropy"]) if row.get("entropy") else None,
                        float(row["deep sleep root mean square of successive differences milliseconds"]) if row.get("deep sleep root mean square of successive differences milliseconds") else None,
                        row.get("data source"),
                    ),
                )
                n += 1
            except Exception:
                pass
    con.commit()
    log_load(con, "hrv_daily", n)
    print(f"  HRV daily: {n} days")

def load_readiness(con):
    path = os.path.join(TAKEOUT, "Physical Activity_GoogleData", "daily_readiness.csv")
    if not os.path.exists(path):
        print("  daily_readiness.csv missing"); return
    n = 0
    with open(path, encoding="utf-8") as f:
        rd = csv.DictReader(f)
        for row in rd:
            try:
                con.execute(
                    "INSERT OR REPLACE INTO fitbit_readiness_daily VALUES (?,?,?,?,?,?,?,?)",
                    (
                        row.get("timestamp"),
                        int(row["score"]) if row.get("score") else None,
                        row.get("type"),
                        row.get("readiness level"),
                        row.get("sleep readiness"),
                        row.get("heart rate variability readiness"),
                        row.get("resting heart rate readiness"),
                        row.get("data source"),
                    ),
                )
                n += 1
            except Exception:
                pass
    con.commit()
    log_load(con, "readiness", n)
    print(f"  Readiness daily: {n} days")

def load_stress_score(con):
    path = os.path.join(TAKEOUT, "Stress Score", "Stress Score.csv")
    if not os.path.exists(path):
        print("  Stress Score.csv missing"); return
    n = 0
    with open(path, encoding="utf-8") as f:
        rd = csv.DictReader(f)
        for row in rd:
            try:
                con.execute(
                    "INSERT OR REPLACE INTO fitbit_stress_score VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        parse_ts_date(row.get("DATE")),
                        row.get("UPDATED_AT"),
                        int(row["STRESS_SCORE"]) if row.get("STRESS_SCORE") else None,
                        int(row["SLEEP_POINTS"]) if row.get("SLEEP_POINTS") else None,
                        int(row["MAX_SLEEP_POINTS"]) if row.get("MAX_SLEEP_POINTS") else None,
                        int(row["RESPONSIVENESS_POINTS"]) if row.get("RESPONSIVENESS_POINTS") else None,
                        int(row["MAX_RESPONSIVENESS_POINTS"]) if row.get("MAX_RESPONSIVENESS_POINTS") else None,
                        int(row["EXERTION_POINTS"]) if row.get("EXERTION_POINTS") else None,
                        int(row["MAX_EXERTION_POINTS"]) if row.get("MAX_EXERTION_POINTS") else None,
                        row.get("STATUS"),
                        1 if str(row.get("CALCULATION_FAILED")).lower() == "true" else 0,
                    ),
                )
                n += 1
            except Exception:
                pass
    con.commit()
    log_load(con, "stress_score", n)
    print(f"  Stress Score: {n} days")

def load_weight(con):
    path = os.path.join(TAKEOUT, "Physical Activity_GoogleData", "weight.csv")
    if not os.path.exists(path):
        return
    n = 0
    with open(path, encoding="utf-8") as f:
        rd = csv.DictReader(f)
        for row in rd:
            try:
                grams = float(row.get("weight grams") or 0)
                if grams <= 0: continue
                con.execute(
                    "INSERT OR REPLACE INTO fitbit_weight VALUES (?,?,?)",
                    (row.get("timestamp"), grams / 1000.0, row.get("data source")),
                )
                n += 1
            except Exception:
                pass
    con.commit()
    log_load(con, "weight", n)
    print(f"  Weight: {n} log entries")

def load_height(con):
    path = os.path.join(TAKEOUT, "Physical Activity_GoogleData", "height.csv")
    if not os.path.exists(path):
        return
    n = 0
    with open(path, encoding="utf-8") as f:
        rd = csv.DictReader(f)
        for row in rd:
            try:
                cm = float(row.get("height centimeters") or row.get("height") or 0)
                if cm <= 0: continue
                con.execute(
                    "INSERT OR REPLACE INTO fitbit_height VALUES (?,?,?)",
                    (row.get("timestamp"), cm, row.get("data source")),
                )
                n += 1
            except Exception:
                pass
    con.commit()
    log_load(con, "height", n)
    print(f"  Height: {n} log entries")

def load_simple_daily_csv(con, fname, table, value_col_map):
    """Generic loader for daily_*.csv files. value_col_map: dict of source_col -> table_col."""
    path = os.path.join(TAKEOUT, "Physical Activity_GoogleData", fname)
    if not os.path.exists(path):
        print(f"  {fname} missing"); return
    n = 0
    with open(path, encoding="utf-8") as f:
        rd = csv.DictReader(f)
        for row in rd:
            try:
                vals = [parse_ts_date(row.get("timestamp"))]
                for src_col, _ in value_col_map.items():
                    v = row.get(src_col)
                    if v in (None, "", "null"):
                        vals.append(None)
                    else:
                        try:
                            vals.append(float(v))
                        except ValueError:
                            vals.append(v)
                vals.append(row.get("data source"))
                placeholders = ",".join("?" * len(vals))
                con.execute(f"INSERT OR REPLACE INTO {table} VALUES ({placeholders})", vals)
                n += 1
            except Exception:
                pass
    con.commit()
    log_load(con, fname, n)
    print(f"  {fname}: {n} rows")

def load_heart_rate_minute(con):
    """Load all heart_rate_YYYY-MM.csv files, downsampling 5-sec readings to per-minute median."""
    files = sorted(glob.glob(os.path.join(TAKEOUT, "Physical Activity_GoogleData", "heart_rate_*.csv")))
    files = [f for f in files if "readme" not in f.lower()]
    print(f"  Found {len(files)} heart_rate monthly files")
    total_rows = 0
    for i, path in enumerate(files):
        # Per-minute bucket: ts_minute -> list of HR values
        buckets = defaultdict(list)
        sources = {}
        with open(path, encoding="utf-8") as f:
            rd = csv.DictReader(f)
            for row in rd:
                try:
                    ts = row["timestamp"]
                    minute_key = ts[:16]  # YYYY-MM-DDTHH:MM
                    hr = float(row["beats per minute"])
                    buckets[minute_key].append(hr)
                    sources[minute_key] = row.get("data source")
                except Exception:
                    pass
        # Write per-minute medians
        rows_inserted = 0
        for minute_key, vals in buckets.items():
            med = statistics.median(vals)
            con.execute(
                "INSERT OR REPLACE INTO fitbit_heart_rate_minute VALUES (?,?,?)",
                (minute_key + ":00Z", med, sources.get(minute_key, "Fitbit")),
            )
            rows_inserted += 1
        con.commit()
        total_rows += rows_inserted
        if (i+1) % 10 == 0 or i == len(files) - 1:
            fname = os.path.basename(path)
            print(f"  ...processed {i+1}/{len(files)}  ({fname})  total minute-rows: {total_rows:,}")
    log_load(con, "heart_rate_minute", total_rows)
    print(f"  HR minute (downsampled to per-min median): {total_rows:,} rows")

def load_steps_daily(con):
    """Aggregate steps_YYYY-MM.csv files into per-day totals."""
    files = sorted(glob.glob(os.path.join(TAKEOUT, "Physical Activity_GoogleData", "steps_*.csv")))
    files = [f for f in files if "readme" not in f.lower()]
    print(f"  Found {len(files)} steps monthly files")
    daily = defaultdict(int)
    source = "Fitbit"
    for path in files:
        with open(path, encoding="utf-8") as f:
            rd = csv.DictReader(f)
            for row in rd:
                try:
                    ts = row["timestamp"]
                    d = ts[:10]
                    steps = int(float(row["steps"]))
                    daily[d] += steps
                    if row.get("data source"):
                        source = row["data source"]
                except Exception:
                    pass
    for d, s in daily.items():
        con.execute("INSERT OR REPLACE INTO fitbit_steps_daily VALUES (?,?,?)", (d, s, source))
    con.commit()
    log_load(con, "steps_daily", len(daily))
    print(f"  Steps daily (aggregated): {len(daily)} days")

# ============================================================
# MAIN
# ============================================================

def main():
    print(f"Fitbit Takeout loader")
    print(f"  Source: {TAKEOUT}")
    print(f"  DB:     {DB_PATH}")
    if not os.path.exists(TAKEOUT):
        print(f"ERROR: Takeout directory not found.")
        sys.exit(1)

    con = sqlite3.connect(DB_PATH)
    init_schema(con)
    print()

    print("Loading daily summary CSVs:")
    load_sleep_score(con)
    load_hrv_daily(con)
    load_readiness(con)
    load_stress_score(con)
    load_weight(con)
    load_height(con)

    load_simple_daily_csv(con, "daily_oxygen_saturation.csv", "fitbit_oxygen_saturation_daily",
        {"average oxygen saturation": "avg_spo2", "minimum oxygen saturation": "min_spo2", "maximum oxygen saturation": "max_spo2"})
    load_simple_daily_csv(con, "daily_respiratory_rate.csv", "fitbit_respiratory_rate_daily",
        {"average breaths per minute": "avg_rate"})
    load_simple_daily_csv(con, "daily_heart_rate_zones.csv", "fitbit_heart_rate_zones_daily",
        {"below zones minutes": "below_zones_min", "fat burn minutes": "fat_burn_min",
         "cardio minutes": "cardio_min", "peak minutes": "peak_min",
         "out of zones minutes": "out_of_range_min"})
    load_simple_daily_csv(con, "daily_sleep_temperature_derivations.csv", "fitbit_sleep_temperature_daily",
        {"temperature deviation celsius": "temperature_deviation_c"})
    load_simple_daily_csv(con, "demographic_vo2max.csv", "fitbit_vo2max",
        {"vo2max": "vo2max", "demographic vo2max": "demographic_vo2max"})

    print()
    print("Loading aggregated daily steps...")
    load_steps_daily(con)

    if not SKIP_HR:
        print()
        print("Loading heart rate minute-level (downsampled from 5-sec to per-min median)...")
        load_heart_rate_minute(con)
    else:
        print("\nSkipping heart_rate per --skip-hr flag")

    print("\n=== Summary ===")
    for t in ["fitbit_sleep_score", "fitbit_hrv_daily", "fitbit_readiness_daily",
              "fitbit_stress_score", "fitbit_weight", "fitbit_oxygen_saturation_daily",
              "fitbit_respiratory_rate_daily", "fitbit_heart_rate_zones_daily",
              "fitbit_sleep_temperature_daily", "fitbit_vo2max",
              "fitbit_steps_daily", "fitbit_heart_rate_minute"]:
        try:
            n = con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
            # Date range
            date_col = "calendar_date" if t != "fitbit_heart_rate_minute" else "substr(timestamp_utc,1,10)"
            if t == "fitbit_weight":
                date_col = "substr(timestamp,1,10)"
            try:
                mn, mx = con.execute(f"SELECT MIN({date_col}), MAX({date_col}) FROM {t}").fetchone()
                rng = f"{mn} -> {mx}" if mn else "(empty)"
            except Exception:
                rng = "?"
            print(f"  {t:<40} {n:>8,} rows  {rng}")
        except Exception as e:
            print(f"  {t:<40} ERROR: {e}")

if __name__ == "__main__":
    main()
