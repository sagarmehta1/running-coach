import sqlite3, os, json
db = os.path.expanduser("~/.garmin-givemydata/garmin.db")
c = sqlite3.connect(db)
cur = c.cursor()

print("=== 21 workout templates in your library ===")
rows = cur.execute("SELECT workout_id, workout_name, sport_type, created_date, updated_date FROM workouts ORDER BY created_date").fetchall()
for r in rows:
    print(f"  {r[3][:10]}  {r[1]!r:40}  ({r[2]})  updated {r[4][:10] if r[4] else '-'}")

print()
print(f"Total: {len(rows)} templates")

# Look at activity names — are any of these clearly programmed names?
print()
print("=== Activity names in your date range (Thanksgiving 11/27 -> 4/19) ===")
runs = cur.execute("""
  SELECT date(start_time_local), activity_name, activity_type,
         ROUND(distance_meters/1000.0,2),
         ROUND(duration_seconds/60.0,1)
  FROM activity
  WHERE activity_type IN ('running','treadmill_running','trail_running')
    AND date(start_time_local) BETWEEN '2025-11-27' AND '2026-04-19'
  ORDER BY start_time_local
""").fetchall()
for r in runs:
    name = r[1] if r[1] else "(unnamed)"
    print(f"  {r[0]}  {name:35}  {r[3]}km  {r[4]}min")
print()
print(f"Total runs in window: {len(runs)}")

# Sample a workout template raw_json to see structure
print()
print("=== Sample workout structure (raw JSON, abbreviated) ===")
sample = cur.execute("SELECT workout_name, raw_json FROM workouts ORDER BY created_date DESC LIMIT 1").fetchone()
print(f"Workout: {sample[0]}")
try:
    j = json.loads(sample[1])
    # Print top-level keys
    print("top-level keys:", list(j.keys())[:30])
    # Print step descriptions if present
    if "workoutSegments" in j:
        for seg in j["workoutSegments"][:2]:
            for step in seg.get("workoutSteps", []):
                desc = step.get("description") or step.get("stepName") or "?"
                target = step.get("targetType", {})
                dur = step.get("endCondition", {})
                print(f"    step: {desc}  target={target}  end={dur}")
except Exception as e:
    print(f"parse error: {e}")
