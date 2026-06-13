import json, urllib.request, base64
from datetime import date, timedelta
from collections import defaultdict
creds = {l.split('=')[0]: l.strip().split('=', 1)[1] for l in open(r'C:\Users\Sagar\projects\running\.intervals_credentials') if '=' in l}
auth = 'Basic ' + base64.b64encode(f"API_KEY:{creds['INTERVALS_API_KEY']}".encode()).decode()
ua = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36'

url = f"https://intervals.icu/api/v1/athlete/{creds['INTERVALS_ATHLETE_ID']}/events?oldest=2026-05-25&newest=2026-07-12"
req = urllib.request.Request(url, headers={'Authorization': auth, 'User-Agent': ua})
data = json.loads(urllib.request.urlopen(req).read())

# Group by week (Mon-Sun)
weeks = defaultdict(lambda: {"mi": 0.0, "n": 0})
for e in data:
    d = date.fromisoformat(e['start_date_local'][:10])
    wk_mon = d - timedelta(days=d.weekday())
    weeks[wk_mon]["mi"] += (e.get('distance', 0) or 0) / 1609.344
    weeks[wk_mon]["n"] += 1

print(f"{'Week of':<12} {'Sessions':>9} {'Miles':>7}")
for w in sorted(weeks):
    print(f"{w.isoformat():<12} {weeks[w]['n']:>9} {weeks[w]['mi']:>7.1f}")
print(f"Total: {sum(w['mi'] for w in weeks.values()):.1f} mi over {len(weeks)} weeks")
