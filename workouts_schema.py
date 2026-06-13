import sqlite3, os
db = os.path.expanduser("~/.garmin-givemydata/garmin.db")
c = sqlite3.connect(db)
cur = c.cursor()

for tbl in ["workouts", "workout_schedule", "training_plans"]:
    print(f"=== {tbl} ===")
    print("columns:")
    cols = cur.execute(f"PRAGMA table_info({tbl})").fetchall()
    for col in cols:
        print(f"  {col[1]} {col[2]}")
    cnt = cur.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()[0]
    print(f"row count: {cnt}")
    if cnt:
        print("sample row:")
        r = cur.execute(f"SELECT * FROM {tbl} LIMIT 1").fetchone()
        for col, val in zip([col[1] for col in cols], r):
            v = str(val)
            if len(v) > 200: v = v[:200] + "..."
            print(f"  {col} = {v}")
    print()
