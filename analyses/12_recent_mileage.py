import sqlite3, os
from datetime import date, timedelta
DB = os.path.expanduser("~/.garmin-givemydata/garmin.db")
con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
cur = con.cursor()

# Last 4 weeks of mileage (Mon-Sun weeks)
today = date(2026, 5, 23)  # Saturday
# Find Monday of current week
days_since_mon = today.weekday()
this_mon = today - timedelta(days=days_since_mon)

print(f"Today: {today.isoformat()} (Sat). This week's Monday: {this_mon.isoformat()}")
print()

for weeks_back in range(0, 5):
    wk_start = this_mon - timedelta(weeks=weeks_back)
    wk_end = wk_start + timedelta(days=6)
    rows = cur.execute("""
      SELECT COUNT(*), ROUND(SUM(distance_meters)/1609.344, 2), ROUND(SUM(duration_seconds)/60.0, 0)
      FROM activity
      WHERE activity_type IN ('running','treadmill_running','trail_running')
        AND date(start_time_local) BETWEEN ? AND ?
    """, (wk_start.isoformat(), wk_end.isoformat())).fetchall()
    n, mi, mn = rows[0]
    label = "(this week so far)" if weeks_back == 0 else ""
    print(f"  Week of {wk_start.isoformat()} ({wk_start.strftime('%a')}-{wk_end.strftime('%a')}): {n} runs, {mi or 0} mi, {int(mn or 0)} min  {label}")
