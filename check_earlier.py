import sqlite3, os
db = os.path.expanduser("~/.garmin-givemydata/garmin.db")
c = sqlite3.connect(db)
cur = c.cursor()

# Everything from earliest available date through 2025-11-30
rows = cur.execute("""
  SELECT date(start_time_local), activity_name, activity_type,
         ROUND(distance_meters/1609.344, 2) AS mi,
         ROUND(duration_seconds/60.0, 1) AS min
  FROM activity
  WHERE activity_type IN ('running','treadmill_running','trail_running')
    AND date(start_time_local) <= '2025-11-30'
  ORDER BY start_time_local
""").fetchall()

print(f"Total runs on/before 2025-11-30: {len(rows)}")
print()
print("All of them (DB starts 2025-11-22):")
for r in rows:
    name = r[1] if r[1] else "(unnamed)"
    print(f"  {r[0]}  {name:50}  {r[3]} mi  {r[4]} min  [{r[2]}]")
