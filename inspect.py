import sqlite3, os
db = os.path.expanduser("~/.garmin-givemydata/garmin.db")
c = sqlite3.connect(db)
cur = c.cursor()

print("--- activity type breakdown ---")
for r in cur.execute("SELECT activity_type, COUNT(*) FROM activity GROUP BY activity_type ORDER BY 2 DESC").fetchall():
    print(r)

print()
print("--- last 8 activities ---")
sql = """
SELECT start_time_local,
       activity_type,
       ROUND(distance_meters/1000.0, 2) AS km,
       ROUND(duration_seconds/60.0, 1) AS min,
       average_hr
FROM activity
ORDER BY start_time_local DESC
LIMIT 8
"""
for r in cur.execute(sql).fetchall():
    print(r)

print()
print("--- monthly volume (running only) ---")
sql = """
SELECT substr(start_time_local, 1, 7) AS month,
       COUNT(*) AS runs,
       ROUND(SUM(distance_meters)/1000.0, 1) AS total_km,
       ROUND(SUM(duration_seconds)/3600.0, 1) AS total_hr
FROM activity
WHERE activity_type LIKE '%running%' OR activity_type LIKE '%run%'
GROUP BY month
ORDER BY month
"""
for r in cur.execute(sql).fetchall():
    print(r)
