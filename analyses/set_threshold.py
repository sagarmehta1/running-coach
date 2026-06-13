"""Set Sagar's running threshold pace + LTHR in intervals.icu."""
import json, base64, urllib.request, urllib.error
creds = {l.split('=')[0]: l.strip().split('=', 1)[1] for l in open(r'C:\Users\Sagar\projects\running\.intervals_credentials') if '=' in l}
ATH = creds['INTERVALS_ATHLETE_ID']
KEY = creds['INTERVALS_API_KEY']
AUTH = 'Basic ' + base64.b64encode(f"API_KEY:{KEY}".encode()).decode()
UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36'

def http(method, path, body=None):
    url = f"https://intervals.icu{path}"
    data = json.dumps(body).encode() if body else None
    req = urllib.request.Request(url, data=data, method=method, headers={
        'Authorization': AUTH, 'User-Agent': UA, 'Content-Type': 'application/json', 'Accept': 'application/json'
    })
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            t = r.read().decode()
            return r.status, json.loads(t) if t else None
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()

# Threshold_pace 0.2951 s/m = 7:55/mi
# LTHR 167
# Recalculate HR zones from LTHR 167 using Friel-style zones (% LTHR upper bounds)
LTHR = 167
hr_zones = [
    round(LTHR * 0.85),   # Z1 upper: 85% (Recovery)
    round(LTHR * 0.89),   # Z2 upper: 89% (Aerobic)
    round(LTHR * 0.94),   # Z3 upper: 94% (Tempo)
    round(LTHR * 0.99),   # Z4 upper: 99% (Threshold)
    round(LTHR * 1.02),   # Z5a upper: 102% (VO2max sub)
    round(LTHR * 1.06),   # Z5b upper: 106% (VO2max)
    198                   # Z5c upper: max HR
]

update_body = {
    "threshold_pace": 0.2951,
    "lthr": LTHR,
    "hr_zones": hr_zones,
}
print(f"PUT update: {update_body}")
status, body = http('PUT', f'/api/v1/athlete/{ATH}/sport-settings/Run', update_body)
print(f"PUT -> {status}")

# Re-fetch to verify
status, run_settings = http('GET', f'/api/v1/athlete/{ATH}/sport-settings/Run')
print(f"\nGET after update: {status}")
if isinstance(run_settings, dict):
    for k in ['threshold_pace', 'lthr', 'max_hr', 'pace_units', 'pace_zones', 'hr_zones']:
        if k in run_settings:
            print(f"  {k} = {run_settings[k]}")
