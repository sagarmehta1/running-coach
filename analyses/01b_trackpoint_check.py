import sqlite3, os
DB = os.path.expanduser("~/.garmin-givemydata/garmin.db")
con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
cur = con.cursor()

cnt = cur.execute("SELECT COUNT(*) FROM activity_trackpoints").fetchone()[0]
print(f"trackpoints rows: {cnt}")

if cnt > 0:
    cols = [c[1] for c in cur.execute("PRAGMA table_info(activity_trackpoints)").fetchall()]
    print("columns:", cols)
    print()
    print("activities with trackpoints:")
    rows = cur.execute("""
      SELECT activity_id, COUNT(*) as n
      FROM activity_trackpoints GROUP BY activity_id
      ORDER BY n DESC LIMIT 5
    """).fetchall()
    for r in rows:
        print(r)
    print()
    print("sample trackpoint:")
    sample = cur.execute("SELECT * FROM activity_trackpoints LIMIT 1").fetchone()
    for col, val in zip(cols, sample):
        print(f"  {col} = {val}")
