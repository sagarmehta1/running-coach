import sqlite3, os, re
db = os.path.expanduser("~/.garmin-givemydata/garmin.db")
c = sqlite3.connect(db)
cur = c.cursor()

GENERIC_RE = re.compile(r"^[A-Z][a-zA-Z\- ]+? Running$")
EXTRA_GENERIC = {"Running", "Treadmill Running"}

def is_programmed(name):
    if not name: return False
    n = name.strip()
    if n in EXTRA_GENERIC: return False
    if GENERIC_RE.match(n): return False
    if "kelly" in n.lower(): return False
    return True

rows = cur.execute("""
  SELECT date(start_time_local), activity_name
  FROM activity
  WHERE activity_type IN ('running','treadmill_running','trail_running')
    AND date(start_time_local) BETWEEN '2025-11-27' AND '2026-04-19'
  ORDER BY start_time_local
""").fetchall()

count = 0
for d, name in rows:
    if is_programmed(name):
        count += 1
        print(f"{count:>2}. {d}  {name}")
        if count == 20: break
