"""Export intervals.icu data to Google Drive for coach routines.

Runs locally, pulls fresh data from intervals.icu, writes JSON to a Drive-synced folder.
The claude.ai coach routines (which can't reach intervals.icu directly) read this JSON
via Google Drive MCP.

Schedule daily via Windows Task Scheduler (e.g., 6 AM ET, before any routine fires).
"""
import os, sys, json, base64, urllib.request, urllib.error
from datetime import datetime, timedelta, date, timezone

CREDS_FILE = r"C:\Users\Sagar\projects\running\.intervals_credentials"
DRIVE_FOLDER = r"G:\My Drive\Sagar Coach"
OUT_FILE = os.path.join(DRIVE_FOLDER, "coach_data.json")
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36"

creds = {}
with open(CREDS_FILE) as f:
    for line in f:
        if "=" in line:
            k, v = line.strip().split("=", 1)
            creds[k] = v
ATHLETE_ID = creds["INTERVALS_ATHLETE_ID"]
API_KEY = creds["INTERVALS_API_KEY"]
AUTH = "Basic " + base64.b64encode(f"API_KEY:{API_KEY}".encode()).decode()


def icu_get(path):
    url = f"https://intervals.icu/api/v1/athlete/{ATHLETE_ID}/{path}"
    req = urllib.request.Request(url, headers={"Authorization": AUTH, "User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode())


def main():
    today = date.today()
    yesterday = today - timedelta(days=1)
    tomorrow = today + timedelta(days=1)
    week_start = today - timedelta(days=7)
    month_start = today - timedelta(days=30)
    week_ahead = today + timedelta(days=7)

    print(f"Exporting coach data for {today.isoformat()}...")

    # Planned events: week window covering yesterday→tomorrow→week_ahead
    events = icu_get(f"events?oldest={yesterday.isoformat()}&newest={week_ahead.isoformat()}")

    # Activities for last 7 days
    activities = icu_get(f"activities?oldest={week_start.isoformat()}&newest={today.isoformat()}")

    # Wellness for last 30 days
    wellness = icu_get(f"wellness?oldest={month_start.isoformat()}&newest={today.isoformat()}")

    # --- Slim each record to only fields the coach needs (keep JSON < 20KB) ---

    def slim_event(e):
        return {
            "date": e.get("start_date_local", "")[:10],
            "name": e.get("name"),
            "description": e.get("description"),
            "type": e.get("type"),
            "target": e.get("target"),
        }

    def slim_activity(a):
        return {
            "date": a.get("start_date_local", "")[:10],
            "name": a.get("name"),
            "distance_mi": round((a.get("distance", 0) or 0) / 1609.34, 2),
            "duration_min": round((a.get("moving_time", 0) or 0) / 60, 1),
            "avg_hr": a.get("average_heartrate"),
            "max_hr": a.get("max_heartrate"),
            "avg_cadence_spm": round((a.get("average_cadence") or 0) * 2, 0) or None,  # cycles → steps
            "training_load": a.get("icu_training_load"),
            "elev_gain_m": a.get("total_elevation_gain"),
            "weather_temp_c": a.get("icu_weather_temp"),
            "weather_dew_c": a.get("icu_weather_dewpoint"),
            "weather_wind_kph": a.get("icu_weather_windspeed"),
        }

    def slim_wellness(w):
        return {
            "date": w.get("id"),
            "hrv": w.get("hrv"),
            "rhr": w.get("restingHR"),
            "sleep_hours": round((w.get("sleepSecs", 0) or 0) / 3600, 2),
            "sleep_score": w.get("sleepScore"),
            "ramp_rate": w.get("rampRate"),
            "atl": w.get("atl"),
            "ctl": w.get("ctl"),
            "readiness": w.get("readiness"),
        }

    slim_events = [slim_event(e) for e in events]
    events_by_date = {}
    for se in slim_events:
        if se["date"]:
            events_by_date.setdefault(se["date"], []).append(se)

    today_event = events_by_date.get(today.isoformat(), [])
    tomorrow_event = events_by_date.get(tomorrow.isoformat(), [])
    yesterday_event = events_by_date.get(yesterday.isoformat(), [])

    runs = [a for a in activities if a.get("type") == "Run"]
    slim_runs = [slim_activity(a) for a in runs]
    yesterday_runs = [r for r in slim_runs if r["date"] == yesterday.isoformat()]
    slim_wellness_list = [slim_wellness(w) for w in wellness]

    out = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "generated_at_local": datetime.now().isoformat(),
        "athlete_id": ATHLETE_ID,
        "dates": {
            "today": today.isoformat(),
            "yesterday": yesterday.isoformat(),
            "tomorrow": tomorrow.isoformat(),
        },
        "today_event": today_event,
        "tomorrow_event": tomorrow_event,
        "yesterday_event": yesterday_event,
        "yesterday_runs": yesterday_runs,
        "events_week": slim_events,
        "activities_week_runs": slim_runs,
        "wellness_30d": slim_wellness_list,
    }

    # Atomic write: temp then rename (Drive Desktop syncs better on full files)
    tmp = OUT_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2, default=str)
    os.replace(tmp, OUT_FILE)

    size_kb = os.path.getsize(OUT_FILE) / 1024
    print(f"Wrote {OUT_FILE} ({size_kb:.1f} KB)")
    print(f"  today_event: {len(today_event)}")
    print(f"  tomorrow_event: {len(tomorrow_event)}")
    print(f"  yesterday_event: {len(yesterday_event)}")
    print(f"  yesterday_runs: {len(yesterday_runs)}")
    print(f"  events_week: {len(events)}")
    print(f"  activities_week_runs: {len(runs)}")
    print(f"  wellness_30d: {len(wellness)}")


if __name__ == "__main__":
    main()
