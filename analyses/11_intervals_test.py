"""Test intervals.icu API connection and pull athlete info."""
import os, sys
import urllib.request, urllib.error
import base64, json

# Load credentials
creds = {}
with open(r"C:\Users\Sagar\projects\running\.intervals_credentials") as f:
    for line in f:
        if "=" in line:
            k, v = line.strip().split("=", 1)
            creds[k] = v

ATHLETE_ID = creds["INTERVALS_ATHLETE_ID"]
API_KEY = creds["INTERVALS_API_KEY"]

# Basic auth: username "API_KEY", password = the key value
auth = base64.b64encode(f"API_KEY:{API_KEY}".encode()).decode()

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36"

def call(path):
    url = f"https://intervals.icu{path}"
    req = urllib.request.Request(url, headers={"Authorization": f"Basic {auth}", "User-Agent": UA, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()
    except Exception as e:
        return None, str(e)

print(f"Athlete ID: {ATHLETE_ID}")
print()

# Athlete profile
status, body = call(f"/api/v1/athlete/{ATHLETE_ID}/profile")
print(f"GET /athlete/{ATHLETE_ID}/profile -> {status}")
if status == 200 and isinstance(body, dict):
    # Print key fields
    a = body.get("athlete", body) if isinstance(body, dict) else body
    interesting = ["name", "email", "sex", "weight", "ftp", "icu_ftp", "icu_threshold_pace",
                   "threshold_pace", "lthr", "max_hr", "city", "country", "timezone",
                   "default_activity_type", "sportSettings"]
    for k in interesting:
        if k in a:
            v = a[k]
            if isinstance(v, (dict, list)):
                v = json.dumps(v)[:200]
            print(f"  {k} = {v}")

# Try listing recent events on calendar (next 7 days)
from datetime import date, timedelta
start = date.today().isoformat()
end = (date.today() + timedelta(days=7)).isoformat()
status, body = call(f"/api/v1/athlete/{ATHLETE_ID}/events?oldest={start}&newest={end}")
print()
print(f"GET events {start}->{end} -> {status}")
if isinstance(body, list):
    print(f"  {len(body)} events scheduled in next 7 days")
    for e in body[:5]:
        print(f"    {e.get('start_date_local','?')[:10]} | {e.get('name','?')} | type={e.get('type','?')}")
elif isinstance(body, str):
    print(f"  body (truncated): {body[:300]}")
