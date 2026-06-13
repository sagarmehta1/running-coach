"""Build structured running workouts and push them to the intervals.icu calendar.

This is a sanitized, reusable version of the workout-programming engine. It contains
the workout "library" (helper functions that emit intervals.icu-compatible workout
dicts) plus a small EXAMPLE plan. Swap in your own plan dict keyed by ISO date.

Credentials are read from a gitignored creds file (KEY=VALUE format) or environment:
    INTERVALS_API_KEY=...
    INTERVALS_ATHLETE_ID=iXXXXXX

Usage:
    python workout_builder.py --dry-run   # print the example plan, don't POST
    python workout_builder.py --push      # upsert the example plan to intervals.icu
"""
import os, sys, json, base64
import urllib.request, urllib.error
from datetime import date, timedelta

UA = "Mozilla/5.0 (compatible; running-coach/1.0)"


def load_creds():
    """Load intervals.icu creds from env vars, else from a .intervals_credentials file."""
    api_key = os.environ.get("INTERVALS_API_KEY")
    athlete_id = os.environ.get("INTERVALS_ATHLETE_ID")
    if api_key and athlete_id:
        return athlete_id, api_key
    here = os.path.dirname(os.path.abspath(__file__))
    for path in (
        os.path.join(here, ".intervals_credentials"),
        os.path.join(os.path.dirname(here), ".intervals_credentials"),
    ):
        if os.path.exists(path):
            creds = {}
            with open(path) as f:
                for line in f:
                    if "=" in line and not line.strip().startswith("#"):
                        k, v = line.strip().split("=", 1)
                        creds[k] = v
            return creds["INTERVALS_ATHLETE_ID"], creds["INTERVALS_API_KEY"]
    raise SystemExit(
        "No credentials found. Set INTERVALS_API_KEY + INTERVALS_ATHLETE_ID env vars, "
        "or copy .intervals_credentials.example to .intervals_credentials and fill it in."
    )


def _auth_header(api_key):
    return "Basic " + base64.b64encode(f"API_KEY:{api_key}".encode()).decode()


def post_events(events, athlete_id, api_key, upsert=True):
    url = f"https://intervals.icu/api/v1/athlete/{athlete_id}/events/bulk?upsert={'true' if upsert else 'false'}"
    body = json.dumps(events).encode()
    req = urllib.request.Request(
        url, data=body, method="POST",
        headers={"Authorization": _auth_header(api_key), "User-Agent": UA,
                 "Content-Type": "application/json", "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()


# ---------- Workout library ----------
# Easy work is governed by an HR cap (pace is just an estimate); quality work uses
# pace targets. Descriptions use the intervals.icu workout DSL.

def wk_easy(miles, hr_cap=140, strides=False, n_strides=6, name=None, extra=""):
    """An easy run with an HR cap. Pace is an estimate; the HR cap is the constraint."""
    desc = (f"- {miles}mi 10:00/mi Pace\n\nHold HR under {hr_cap} bpm — slow down if HR "
            f"creeps above. Pace is an estimate; HR cap is the constraint.")
    if strides:
        # Strides with walking recovery between reps.
        desc += f"\n\n{n_strides}x\n- 0.06mi 6:00/mi Pace\n- 60s 20:00/mi Pace Walk"
    if extra:
        desc += f"\n\n{extra}"
    if not name:
        name = f"Easy {miles}mi" + (f" + {n_strides} strides" if strides else "")
    return {"name": name, "description": desc, "type": "Run"}


def wk_long(miles, hr_low=140, hr_cap=155, name=None):
    """A long aerobic run."""
    desc = f"- {miles}mi 9:15/mi Pace\n\nSteady aerobic effort, HR {hr_low}-{hr_cap}. Pace is an estimate."
    return {"name": name or f"Long run {miles}mi steady", "description": desc, "type": "Run"}


def wk_mlr(miles, name=None):
    """Medium-long run. Steady aerobic effort; distance is the work."""
    desc = (f"- {miles}mi 9:15/mi Pace\n\nMEDIUM-LONG RUN. Steady aerobic effort, HR 140-155. "
            f"Pace is an estimate; effort is the constraint. Time on feet builds marathon endurance.")
    return {"name": name or f"MLR {miles}mi", "description": desc, "type": "Run"}


def wk_intervals(name, warmup_min, n_reps, rep_pace_per_mi, rep_meters, recovery_sec, cooldown_min, extra=""):
    """Generic VO2/speed intervals. rep_pace_per_mi e.g. '6:30'."""
    desc = (
        f"- {warmup_min}m 10:00/mi Pace Warmup\n\n"
        f"{n_reps}x\n"
        f"- {rep_meters}mtr {rep_pace_per_mi}/mi Pace\n"
        f"- {recovery_sec}s 10:30/mi Pace Recovery\n\n"
        f"- {cooldown_min}m 10:00/mi Pace Cooldown"
    )
    if extra:
        desc += f"\n\n{extra}"
    return {"name": name, "description": desc, "type": "Run"}


def wk_lt(total_miles, lt_miles, lt_pace_per_mi, lthr=None, name=None, extra=""):
    """Lactate-threshold-embedded run: warmup + sustained LT segment + cooldown."""
    warmup = max(2, (total_miles - lt_miles - 1.5))
    cooldown = max(1, total_miles - warmup - lt_miles)
    hr_note = f" HR should reach LTHR (~{lthr}) by the end of the segment." if lthr else ""
    desc = (
        f"- {warmup}mi 9:30/mi Pace Warmup\n\n"
        f"- {lt_miles}mi {lt_pace_per_mi}/mi Pace\n\n"
        f"- {cooldown}mi 9:30/mi Pace Cooldown\n\n"
        f"LACTATE THRESHOLD RUN. Hold {lt_pace_per_mi}/mi continuously for the {lt_miles}mi block."
        f"{hr_note} 'Comfortably hard' — controlled and sustained, not racing."
    )
    if extra:
        desc += f"\n\n{extra}"
    return {"name": name or f"LT run {total_miles}mi w/ {lt_miles}mi @ {lt_pace_per_mi}/mi",
            "description": desc, "type": "Run"}


def wk_mp_long(total_miles, mp_miles, mp_pace_per_mi, name=None):
    """Long run with a marathon-pace segment — a highly race-specific session."""
    warmup = 2
    cooldown = total_miles - warmup - mp_miles
    desc = (
        f"- {warmup}mi 9:30/mi Pace Warmup\n\n"
        f"- {mp_miles}mi {mp_pace_per_mi}/mi Pace\n\n"
        f"- {cooldown}mi 9:30/mi Pace Cooldown\n\n"
        f"MARATHON-PACE LONG RUN. Hold goal marathon pace ({mp_pace_per_mi}/mi) for the "
        f"{mp_miles}mi segment. A strong predictor of marathon readiness."
    )
    return {"name": name or f"MP-Long {total_miles}mi w/ {mp_miles}mi @ MP", "description": desc, "type": "Run"}


def wk_travel_easy(miles, location="travel", hr_cap=160, name=None):
    """Easy run while traveling at altitude — relaxed HR cap (altitude elevates HR)."""
    desc = (
        f"- {miles}mi 11:00/mi Pace\n\n"
        f"ALTITUDE EASY ({location}). Pace will feel ~30-60s/mi slower for the same effort. "
        f"HR cap relaxed to {hr_cap} because altitude elevates HR. If breathing is labored, "
        f"slow down — RPE matters more than pace up high. Hydrate aggressively."
    )
    return {"name": name or f"Travel easy {miles}mi @ {location}", "description": desc, "type": "Run"}


def wk_rest():
    """Signals a rest day (no workout posted)."""
    return None


# ---------- Example plan ----------
# Replace this with your own plan dict keyed by ISO date "YYYY-MM-DD".
# Dates here are relative to today so the example is always near the calendar.
def example_plan(start=None):
    start = start or date.today()
    d = lambda n: (start + timedelta(days=n)).isoformat()
    return {
        d(0): wk_easy(5, hr_cap=145, strides=True, name="Mon: 5mi easy + 6 strides"),
        d(1): wk_intervals("Tue: 5x800m @ 5K pace", warmup_min=15, n_reps=5,
                           rep_pace_per_mi="6:30", rep_meters=800, recovery_sec=90, cooldown_min=10,
                           extra="Controlled, not max. Quality day."),
        d(2): wk_easy(5, name="Wed: 5mi easy"),
        d(3): wk_mlr(8, name="Thu: 8mi medium-long run"),
        d(4): wk_easy(3, hr_cap=140, name="Fri: 3mi very easy"),
        d(5): wk_lt(8, 4, lt_pace_per_mi="7:45", lthr=180, name="Sat: 8mi w/ 4mi @ LT"),
        d(6): wk_long(12, name="Sun: 12mi long run"),
    }


def main():
    dry = "--push" not in sys.argv
    plan = example_plan()
    events = []
    for iso, w in sorted(plan.items()):
        if w is None:
            print(f"{iso}  REST")
            continue
        print(f"{iso}  {w['name']}")
        events.append({**w, "category": "WORKOUT", "start_date_local": f"{iso}T00:00:00"})

    if dry:
        print(f"\n[dry-run] {len(events)} workouts. Re-run with --push to upload.")
        return
    athlete_id, api_key = load_creds()
    status, resp = post_events(events, athlete_id, api_key)
    print(f"\nResponse: {status}")


if __name__ == "__main__":
    main()
