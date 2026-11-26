import zipfile, io, sys
from fitparse import FitFile

path = sys.argv[1]
zf = zipfile.ZipFile(path)
fitname = [n for n in zf.namelist() if n.lower().endswith('.fit')][0]
data = zf.read(fitname)
ff = FitFile(io.BytesIO(data))

recs = []
for msg in ff.get_messages('record'):
    d = {f.name: f.value for f in msg.fields}
    t = d.get('timestamp')
    spd = d.get('enhanced_speed')
    if spd is None:
        spd = d.get('speed')
    dist = d.get('distance')
    if t is None or spd is None:
        continue
    recs.append((t, float(spd), dist))

recs.sort(key=lambda r: r[0])
t0 = recs[0][0]
secs = [(r[0] - t0).total_seconds() for r in recs]
spd = [r[1] for r in recs]
dist = [r[2] for r in recs]
n = len(recs)

THRESH = 1609.344 / 420.0  # 7:00/mi in m/s = 3.8318

def pace(mps):
    if mps <= 0: return "--:--"
    s = 1609.344 / mps
    return f"{int(s//60)}:{int(round(s%60)):02d}"

def smooth(spd, secs, half):
    out = [0.0]*n
    for i in range(n):
        lo = hi = i
        while lo > 0 and secs[i]-secs[lo-1] <= half: lo -= 1
        while hi < n-1 and secs[hi+1]-secs[i] <= half: hi += 1
        out[i] = sum(spd[lo:hi+1])/(hi-lo+1)
    return out

def longest(series):
    best = (0.0, None, None)
    i = 0
    while i < n:
        if series[i] >= THRESH:
            j = i
            while j+1 < n and series[j+1] >= THRESH: j += 1
            dur = secs[j]-secs[i]
            if dur > best[0]: best = (dur, i, j)
            i = j+1
        else:
            i += 1
    return best

total_time = secs[-1]-secs[0]
print(f"records: {n}  cadence~{total_time/max(n-1,1):.1f}s  total {total_time:.0f}s  dist {dist[-1]:.0f}m")
print(f"sub-7 threshold: {THRESH:.4f} m/s\n")

for label, half in [("RAW (instantaneous)", 0), ("SMOOTH 5s", 2), ("SMOOTH 11s", 5)]:
    series = spd if half == 0 else smooth(spd, secs, half)
    dur, si, ei = longest(series)
    if si is None:
        print(f"{label}: no sub-7 stretch"); continue
    dspan = (dist[ei]-dist[si]) if (dist[si] is not None and dist[ei] is not None) else None
    sub7_time = sum((secs[k+1]-secs[k]) for k in range(n-1) if series[k] >= THRESH)
    start_mi = dist[si]/1609.344 if dist[si] is not None else None
    end_mi = dist[ei]/1609.344 if dist[ei] is not None else None
    avg = dspan/dur if (dspan and dur) else None
    print(f"{label}:")
    print(f"   longest sub-7 stretch = {int(dur//60)}:{int(dur%60):02d}  ({dur:.0f}s)")
    if dspan is not None:
        print(f"   covered {dspan:.0f}m ({dspan/1609.344:.2f} mi), from mile {start_mi:.2f} to {end_mi:.2f}")
    if avg:
        print(f"   avg pace over that stretch: {pace(avg)}/mi")
    print(f"   total time spent sub-7 (whole race): {int(sub7_time//60)}:{int(sub7_time%60):02d}")
    print()
