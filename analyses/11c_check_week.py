import json, urllib.request, base64
creds = {l.split('=')[0]: l.strip().split('=', 1)[1] for l in open(r'C:\Users\Sagar\projects\running\.intervals_credentials') if '=' in l}
auth = 'Basic ' + base64.b64encode(f"API_KEY:{creds['INTERVALS_API_KEY']}".encode()).decode()
ua = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36'

url = f"https://intervals.icu/api/v1/athlete/{creds['INTERVALS_ATHLETE_ID']}/events?oldest=2026-05-25&newest=2026-06-07"
req = urllib.request.Request(url, headers={'Authorization': auth, 'User-Agent': ua})
data = json.loads(urllib.request.urlopen(req).read())

total_dist_m = 0
total_time_s = 0
print(f"{len(data)} events found")
print()
print(f"{'Date':<11} {'Name':<55} {'Dist (mi)':>10} {'Time':>8}")
print("-" * 86)
for e in sorted(data, key=lambda x: x.get('start_date_local','')):
    name = e.get('name', '')
    if len(name) > 54: name = name[:51] + "..."
    dist = e.get('distance', 0) or 0
    time_s = e.get('moving_time', 0) or 0
    mi = dist / 1609.344 if dist else 0
    total_dist_m += dist
    total_time_s += time_s
    print(f"{e['start_date_local'][:10]:<11} {name:<55} {mi:>10.2f} {time_s//60:>5}min")

print()
print(f"Total planned: {total_dist_m/1609.344:.2f} mi, {total_time_s//60} min ({total_time_s/3600:.2f} hr)")
