import json, urllib.request, base64
creds = {l.split('=')[0]: l.strip().split('=', 1)[1] for l in open(r'C:\Users\Sagar\projects\running\.intervals_credentials') if '=' in l}
auth = 'Basic ' + base64.b64encode(f"API_KEY:{creds['INTERVALS_API_KEY']}".encode()).decode()
ua = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36'
url = f"https://intervals.icu/api/v1/athlete/{creds['INTERVALS_ATHLETE_ID']}/events?oldest=2026-06-02&newest=2026-06-02"
req = urllib.request.Request(url, headers={'Authorization': auth, 'User-Agent': ua})
data = json.loads(urllib.request.urlopen(req).read())
for e in data:
    print(json.dumps({k: e[k] for k in ['name','start_date_local','moving_time','workout_doc','target','distance'] if k in e}, indent=2))
