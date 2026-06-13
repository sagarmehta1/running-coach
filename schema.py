import sqlite3, os
db = os.path.expanduser("~/.garmin-givemydata/garmin.db")
c = sqlite3.connect(db)
cur = c.cursor()

print("--- all tables ---")
for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name").fetchall():
    print(r[0])

print()
print("--- activity columns ---")
for r in cur.execute("PRAGMA table_info(activity)").fetchall():
    print(r[1], r[2])
