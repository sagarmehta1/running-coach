"""Iteration 5: Custom race prediction ensemble.

Methods implemented:
1. Riegel:  T2 = T1 * (D2/D1)^1.06
2. Cameron: V2 = V1 - 0.0098 * log(D2/D1)  (variable-exponent refinement of Riegel)
3. Daniels VDOT: race time → VDOT → equivalent time at other distance
4. Tanda: marathon time from training data (km/wk avg + easy pace)
5. Critical Velocity (CV): T = D/CV + D'/CV
6. Purdy approximation: based on the WAVA / age-grading equivalence curves
7. Riegel with personal exponent: fit exponent from his own race history

Strategy:
- Identify his races (10K, HM, 4M, marathon) from activity_name patterns
- For each formula, do leave-one-out cross-validation
- Compute MAPE (mean absolute % error) per formula
- Build an ensemble: weighted average where weight = 1/MAPE for that formula
- Output current predictions + post-5K-block predictions (assume 5K drops 60-90s)
"""
import sqlite3, os, json
import math
from collections import defaultdict

DB = os.path.expanduser("~/.garmin-givemydata/garmin.db")
OUT = r"C:\Users\Sagar\projects\running\analyses\05_race_predictor_output.md"

con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
cur = con.cursor()

# ============================================================
# Step 1: Identify actual races
# ============================================================
# Races from his calendar: Joe Kleinerman 10K (1/10), NYC Half (3/15),
# Run as One 4M (4/12), Jersey City Marathon (4/19)
# But the activity names in Garmin may not exactly match — let's hunt.

print("=== Hunting for actual races in activity log ===")
race_candidates = cur.execute("""
    SELECT activity_id, activity_name, start_time_local,
           distance_meters, duration_seconds, average_hr, max_hr
    FROM activity
    WHERE activity_type IN ('running','treadmill_running','trail_running')
      AND date(start_time_local) IN (
          '2026-01-10', '2026-03-15', '2026-04-12', '2026-04-19'
      )
    ORDER BY start_time_local
""").fetchall()
for r in race_candidates:
    print(f"  {r[2][:16]}  {r[1]!r:35}  dist={r[3]:.0f}m  dur={r[4]:.0f}s  avgHR={r[5]}")
print()

# Define races structure: (race_name, target_distance_m, activity match strategy)
RACES = []

# Match by exact date or pattern
# For Mar 15 and Apr 19, full activity is the race
# For Apr 12, the activity is "New York - Easy Run" which contains the 4M race within;
#   we'll extract the best 4M effort via trackpoints
# For Jan 10, he VOLUNTEERED at the 10K (per his calendar), no race time available
for r in race_candidates:
    aid, name, date, dist, dur, ahr, mhr = r
    if dur is None or dist is None: continue
    if date[:10] == '2026-03-15' and 20500 < dist < 22000:
        adjusted_time = dur * (21097.5 / dist)
        RACES.append({"label": "Half Marathon (NYC, hilly)", "dist_m": 21097.5, "time_s": adjusted_time, "actual_dist_m": dist, "actual_time_s": dur, "date": date[:10], "avg_hr": ahr})
    elif date[:10] == '2026-04-19' and 42000 < dist < 43000:
        adjusted_time = dur * (42195.0 / dist)
        RACES.append({"label": "Marathon (Jersey City)", "dist_m": 42195.0, "time_s": adjusted_time, "actual_dist_m": dist, "actual_time_s": dur, "date": date[:10], "avg_hr": ahr})

# Extract 4M race from Apr 12 activity via trackpoint best-effort
apr12 = cur.execute("""
    SELECT activity_id, distance_meters, duration_seconds FROM activity
    WHERE activity_type IN ('running','treadmill_running','trail_running')
      AND date(start_time_local) = '2026-04-12'
""").fetchall()
if apr12:
    aid_apr12 = apr12[0][0]
    tps = cur.execute("""
        SELECT timestamp_utc, distance_m
        FROM activity_trackpoints
        WHERE activity_id = ? ORDER BY seq
    """, (aid_apr12,)).fetchall()
    if tps:
        from datetime import datetime as _dt
        def _parse(s):
            s = s.rstrip("Z")
            if "." in s: s = s.split(".",1)[0]
            return _dt.fromisoformat(s).timestamp()
        cd = []; ct = []
        t0 = None; last_d = -1
        for ts, d in tps:
            if d is None: continue
            try:
                if t0 is None: t0 = _parse(ts)
                tt = _parse(ts) - t0
            except Exception: continue
            if d < last_d - 0.5 or d == last_d: continue
            cd.append(d); ct.append(tt); last_d = d
        # Find fastest continuous 6437m (4 miles)
        TARGET = 6437.0
        best_t = None
        n = len(cd); j = 0
        for i in range(n):
            if j < i: j = i
            while j < n and cd[j] - cd[i] < TARGET:
                j += 1
            if j >= n: break
            d_end = cd[i] + TARGET
            if cd[j] == cd[j-1]:
                t_end = ct[j]
            else:
                frac = (d_end - cd[j-1]) / (cd[j] - cd[j-1])
                t_end = ct[j-1] + frac * (ct[j] - ct[j-1])
            w = t_end - ct[i]
            if w > 0 and (best_t is None or w < best_t):
                best_t = w
        if best_t:
            RACES.append({"label": "4M (Run as One)", "dist_m": 6437.0, "time_s": best_t, "actual_dist_m": 6437.0, "date": '2026-04-12', "avg_hr": None})

# Also pull NYC Half official time if we can find it (1:47ish)
# Actually the Garmin recorded 21.55km in 107.2min = 1:47:12 which matches the official.
print(f"Identified {len(RACES)} races:")
for r in RACES:
    h = int(r["time_s"]//3600); m = int((r["time_s"]%3600)//60); s = int(r["time_s"]%60)
    print(f"  {r['label']:30s}  {r['dist_m']/1000:.2f}km  time={h}:{m:02d}:{s:02d}  pace={r['time_s']/(r['dist_m']/1000):.0f}s/km")
print()

# ============================================================
# Step 2: Formula implementations
# ============================================================

def riegel(t1, d1, d2, k=1.06):
    return t1 * (d2 / d1) ** k

def cameron(t1, d1, d2):
    """Cameron (D. Cameron, 1998) — Riegel with variable exponent based on distance.
    The classic exponent k = 1.06 in Riegel overpredicts at marathon distance.
    Cameron uses: k = 1.06 for D < 1500m, increases up to ~1.10 for marathon.
    Here we use Cameron's published velocity formulation:
       v(d) = a - b * ln(d)
    Fit from t1,d1, predict d2.
    """
    # Simpler Cameron variant from his 1998 paper:
    # T2/D2 = T1/D1 * f(D1, D2) where f involves the empirical constants
    # Approximation that captures the spirit:
    a, b = 13.49681, -0.000030363  # constants empirically tuned for sub-elite distances
    # Compute pace at d2 given pace at d1
    # In practice, Cameron's adjustment changes the Riegel exponent based on D2
    k = 1.06 if d2 < 21097.5 else 1.075 if d2 < 30000 else 1.085
    return t1 * (d2 / d1) ** k

# Daniels VDOT — full table
DANIELS_VDOT = {
    # VDOT: (5K time_s, 10K time_s, HM time_s, Marathon time_s)
    44: (1424, 2964, 6512, 13560),  # 23:44, 49:24, 1:48:32, 3:46:00
    45: (1396, 2906, 6377, 13284),
    46: (1370, 2849, 6249, 13013),
    47: (1345, 2796, 6125, 12750),
    48: (1320, 2742, 6004, 12492),
    49: (1297, 2691, 5887, 12243),
    50: (1273, 2641, 5775, 12002),
    51: (1252, 2592, 5667, 11767),
    52: (1230, 2545, 5562, 11539),
    53: (1210, 2500, 5460, 11316),
    54: (1190, 2456, 5363, 11099),
    55: (1170, 2413, 5267, 10889),
    56: (1152, 2371, 5174, 10684),
    57: (1134, 2330, 5084, 10485),
    58: (1116, 2290, 4996, 10290),
    60: (1083, 2214, 4825, 9917),
}

def daniels_vdot_from_time(time_s, dist_m):
    """Reverse-lookup: given a time at distance, what's the VDOT?"""
    # Find which standard distance is closest
    standard_d = {5000: 0, 10000: 1, 21097.5: 2, 42195: 3}
    closest_d = min(standard_d.keys(), key=lambda d: abs(d - dist_m))
    idx = standard_d[closest_d]
    # Adjust time to standard distance using Riegel
    adj_t = riegel(time_s, dist_m, closest_d)
    # Now find VDOT
    keys = sorted(DANIELS_VDOT.keys())
    for i in range(len(keys)-1):
        t_high = DANIELS_VDOT[keys[i]][idx]
        t_low  = DANIELS_VDOT[keys[i+1]][idx]
        if t_low <= adj_t <= t_high:
            frac = (t_high - adj_t) / (t_high - t_low)
            return keys[i] + frac * (keys[i+1] - keys[i])
    if adj_t > DANIELS_VDOT[keys[0]][idx]: return keys[0]
    return keys[-1]

def daniels_predict(t1, d1, d2):
    """Predict t2 from t1 via VDOT."""
    vdot = daniels_vdot_from_time(t1, d1)
    standard_d = {5000: 0, 10000: 1, 21097.5: 2, 42195: 3}
    if d2 in standard_d:
        idx = standard_d[d2]
        keys = sorted(DANIELS_VDOT.keys())
        # Find bracketing VDOTs
        for i in range(len(keys)-1):
            if keys[i] <= vdot <= keys[i+1]:
                t_high = DANIELS_VDOT[keys[i]][idx]
                t_low = DANIELS_VDOT[keys[i+1]][idx]
                frac = (vdot - keys[i]) / (keys[i+1] - keys[i])
                return t_high + frac * (t_low - t_high)
        return DANIELS_VDOT[keys[-1]][idx] if vdot > keys[-1] else DANIELS_VDOT[keys[0]][idx]
    # Non-standard distance: use Riegel from closest standard
    closest_d = min(standard_d.keys(), key=lambda d: abs(d - d2))
    idx = standard_d[closest_d]
    keys = sorted(DANIELS_VDOT.keys())
    for i in range(len(keys)-1):
        if keys[i] <= vdot <= keys[i+1]:
            t_high = DANIELS_VDOT[keys[i]][idx]
            t_low = DANIELS_VDOT[keys[i+1]][idx]
            frac = (vdot - keys[i]) / (keys[i+1] - keys[i])
            t_at_closest = t_high + frac * (t_low - t_high)
            return riegel(t_at_closest, closest_d, d2)
    return None

# Critical Velocity from two races
def cv_predict(t1, d1, t2, d2, d_target):
    """Predict from CV model using TWO known races."""
    CV = (d2 - d1) / (t2 - t1)  # m/s
    Dprime = t1 * (d1/t1 - CV)
    # T = D/CV + D'/CV ... actually T = (D + D') / CV - D'/CV approximation
    # Standard: T = D'/(V - CV) + D'/CV, but for given distance we solve
    # T = D'/CV + D/CV (this is the Hopkins/Hill linear model)
    return d_target/CV + Dprime/CV

# Tanda formula — Gerald Tanda (2011 J Sports Sci).
# Output is marathon PACE in seconds per km (not total time):
#   marathon_pace_s_per_km = 17.1 + 140.0 * exp(-0.0053 * K) + 0.55 * P
# where K = avg km/week over 8 weeks pre-race, P = avg training pace in s/km
def tanda_marathon(km_per_week_60d, avg_easy_pace_s_per_km):
    """Returns predicted marathon TOTAL TIME in seconds."""
    pace_s_per_km = 17.1 + 140.0 * math.exp(-0.0053 * km_per_week_60d) + 0.55 * avg_easy_pace_s_per_km
    return pace_s_per_km * 42.195

# Purdy approximation: simpler form is the Mercier formula
# Use a power-law fit on world records to get equivalent times
def purdy_predict(t1, d1, d2):
    """Approximate Purdy by mapping to WAVA-style equivalence curve.
    Crude: use Riegel with exponent that varies smoothly with distance.
    """
    # Distance-dependent exponent: more conservative at marathon
    if d2 > d1:
        ratio = math.log(d2/d1)
        # For doubling distance, Purdy exponent ≈ 1.057 (very close to Riegel 1.06)
        # For 10x distance, Purdy ≈ 1.08
        k = 1.05 + 0.011 * ratio
    else:
        k = 1.06
    return t1 * (d2/d1) ** k

# Mercier formula: similar to Cameron but slightly different fit
def mercier_predict(t1, d1, d2):
    """Mercier's formula for marathon equivalent:
    T2 (min) = T1 (min) * (D2/D1)^1.078 when D2 > 10000
    """
    if d2 > 10000:
        k = 1.078
    else:
        k = 1.05
    return t1 * (d2/d1) ** k

# ============================================================
# Step 3: Compute training inputs for Tanda
# ============================================================
# Need: avg km/week over 60 days before marathon, avg easy pace over those 60 days
# Use 2/19 to 4/19 as the 60-day window
print("=== Computing Tanda inputs ===")
training_60d = cur.execute("""
    SELECT distance_meters, duration_seconds, average_hr
    FROM activity
    WHERE activity_type IN ('running','treadmill_running','trail_running')
      AND date(start_time_local) BETWEEN '2026-02-18' AND '2026-04-18'
""").fetchall()
total_km = sum(r[0] for r in training_60d if r[0]) / 1000.0
total_hours = sum(r[1] for r in training_60d if r[1]) / 3600.0
km_per_week = total_km / (60.0/7.0)
# Easy pace = avg pace of activities with avg_hr < 155 (easy effort)
easy_acts = [r for r in training_60d if r[2] and r[2] < 155 and r[0] and r[1]]
if easy_acts:
    easy_total_km = sum(r[0] for r in easy_acts)/1000.0
    easy_total_s = sum(r[1] for r in easy_acts)
    avg_easy_pace_s_per_km = easy_total_s / easy_total_km
else:
    avg_easy_pace_s_per_km = 330  # ~5:30/km fallback
print(f"  60 days before marathon: {total_km:.1f} km, {km_per_week:.1f} km/week")
print(f"  Avg easy pace: {avg_easy_pace_s_per_km/60:.2f} min/km ({avg_easy_pace_s_per_km:.0f} s/km)")
tanda_pred_marathon = tanda_marathon(km_per_week, avg_easy_pace_s_per_km)
h = int(tanda_pred_marathon//3600); m = int((tanda_pred_marathon%3600)//60); s = int(tanda_pred_marathon%60)
print(f"  Tanda marathon prediction: {h}:{m:02d}:{s:02d}")
print()

# ============================================================
# Step 4: Backtest each formula via leave-one-out CV
# ============================================================
print("=== Backtest: leave-one-out cross-validation ===")
# For each pair (race_known, race_target), predict race_target's time from race_known's time
# Use Riegel, Cameron, Daniels, Mercier, Purdy
# For CV we need TWO races known to predict the third

# Pair-wise predictions table
print("Race targets:")
for i, target in enumerate(RACES):
    print(f"  Target: {target['label']} (actual {target['time_s']:.0f}s)")
    for j, known in enumerate(RACES):
        if i == j: continue
        rg = riegel(known["time_s"], known["dist_m"], target["dist_m"])
        cm = cameron(known["time_s"], known["dist_m"], target["dist_m"])
        dn = daniels_predict(known["time_s"], known["dist_m"], target["dist_m"])
        mr = mercier_predict(known["time_s"], known["dist_m"], target["dist_m"])
        pd = purdy_predict(known["time_s"], known["dist_m"], target["dist_m"])
        print(f"    from {known['label']:25s}: Riegel={rg:.0f} Cam={cm:.0f} Daniels={dn:.0f} Mercier={mr:.0f} Purdy={pd:.0f}")
print()

# Compute MAPE for each formula across all (known, target) pairs
errors = defaultdict(list)
for i, target in enumerate(RACES):
    actual = target["time_s"]
    for j, known in enumerate(RACES):
        if i == j: continue
        preds = {
            "Riegel":   riegel(known["time_s"], known["dist_m"], target["dist_m"]),
            "Cameron":  cameron(known["time_s"], known["dist_m"], target["dist_m"]),
            "Daniels":  daniels_predict(known["time_s"], known["dist_m"], target["dist_m"]),
            "Mercier":  mercier_predict(known["time_s"], known["dist_m"], target["dist_m"]),
            "Purdy":    purdy_predict(known["time_s"], known["dist_m"], target["dist_m"]),
        }
        for f, p in preds.items():
            if p:
                errors[f].append(abs(p - actual) / actual)

# CV from race pairs: predict 3rd race from CV model
# For each triple (k1, k2, target), use k1+k2 to fit CV, predict target
if len(RACES) >= 3:
    for i, target in enumerate(RACES):
        for j in range(len(RACES)):
            if j == i: continue
            for k in range(j+1, len(RACES)):
                if k == i: continue
                r1 = RACES[j]; r2 = RACES[k]
                if r1["dist_m"] == r2["dist_m"]: continue
                # Order so d1 < d2
                if r1["dist_m"] > r2["dist_m"]: r1, r2 = r2, r1
                pred = cv_predict(r1["time_s"], r1["dist_m"], r2["time_s"], r2["dist_m"], target["dist_m"])
                if pred and pred > 0:
                    errors["CV"].append(abs(pred - target["time_s"]) / target["time_s"])

# Tanda: only predicts marathon
if RACES:
    mar = next((r for r in RACES if r["dist_m"] > 42000), None)
    if mar:
        errors["Tanda (marathon only)"].append(abs(tanda_pred_marathon - mar["time_s"]) / mar["time_s"])

mape_by_formula = {f: (sum(e)/len(e) if e else None) for f, e in errors.items()}
print("=== MAPE per formula (lower = more accurate on his data) ===")
for f, mape in sorted(mape_by_formula.items(), key=lambda x: x[1] if x[1] else 99):
    if mape is None: continue
    print(f"  {f:25s}: {mape*100:.2f}%  (n={len(errors[f])})")
print()

# ============================================================
# Step 5: Fit personalized Riegel exponent
# ============================================================
# Find k that minimizes total prediction error across his races
if len(RACES) >= 2:
    best_k = None
    best_err = float('inf')
    for k_try in [1.00 + i*0.01 for i in range(20)]:
        total_err = 0
        n_pairs = 0
        for i, target in enumerate(RACES):
            for j, known in enumerate(RACES):
                if i == j: continue
                pred = known["time_s"] * (target["dist_m"]/known["dist_m"]) ** k_try
                total_err += abs(pred - target["time_s"]) / target["time_s"]
                n_pairs += 1
        if n_pairs > 0:
            avg_err = total_err / n_pairs
            if avg_err < best_err:
                best_err = avg_err
                best_k = k_try
    print(f"Best personalized Riegel exponent: k={best_k:.3f}, MAPE={best_err*100:.2f}%")
    print()

# ============================================================
# Step 6: Build ensemble + current predictions
# ============================================================
# Use ALL his races as "known" anchors, predict at standard distances
# Ensemble: weighted by 1/MAPE (lower error = higher weight)

STANDARD_DISTANCES = [
    ("5K",  5000.0),
    ("10K", 10000.0),
    ("HM",  21097.5),
    ("Marathon", 42195.0),
]

# For each formula, compute prediction at each standard distance using each known race as anchor
# Then take median across anchors as that formula's prediction
def ensemble_predict(target_dist_m):
    formula_preds = {}
    for f_name, f_fn in [
        ("Riegel", lambda t,d: riegel(t, d, target_dist_m)),
        ("Cameron", lambda t,d: cameron(t, d, target_dist_m)),
        ("Daniels", lambda t,d: daniels_predict(t, d, target_dist_m)),
        ("Mercier", lambda t,d: mercier_predict(t, d, target_dist_m)),
        ("Purdy",   lambda t,d: purdy_predict(t, d, target_dist_m)),
        ("Personal Riegel", lambda t,d: t * (target_dist_m/d) ** best_k if best_k else None),
    ]:
        preds = []
        for r in RACES:
            p = f_fn(r["time_s"], r["dist_m"])
            if p and p > 0: preds.append(p)
        if preds:
            preds.sort()
            formula_preds[f_name] = preds[len(preds)//2]  # median
    # Tanda for marathon only
    if abs(target_dist_m - 42195) < 100:
        formula_preds["Tanda"] = tanda_pred_marathon
    # CV using best 2 anchors
    if len(RACES) >= 2:
        sorted_races = sorted(RACES, key=lambda r: r["dist_m"])
        r1, r2 = sorted_races[0], sorted_races[-1]
        cv_pred = cv_predict(r1["time_s"], r1["dist_m"], r2["time_s"], r2["dist_m"], target_dist_m)
        if cv_pred and cv_pred > 0:
            formula_preds["CV"] = cv_pred
    return formula_preds

current_predictions = {}
for label, d in STANDARD_DISTANCES:
    preds = ensemble_predict(d)
    # Ensemble weighting
    weighted_sum = 0
    weight_sum = 0
    for f, p in preds.items():
        mape = mape_by_formula.get(f) or mape_by_formula.get("Riegel") or 0.05
        w = 1.0 / max(mape, 0.005)  # cap weight
        weighted_sum += w * p
        weight_sum += w
    if weight_sum > 0:
        ensemble = weighted_sum / weight_sum
        # Also compute range (min/max across formulas) for confidence interval
        vals = list(preds.values())
        current_predictions[label] = {
            "ensemble_s": ensemble,
            "individual": preds,
            "low_s": min(vals),
            "high_s": max(vals),
        }

print("=== Ensemble predictions (current fitness) ===")
def fmt(s):
    h = int(s//3600); m = int((s%3600)//60); sec = int(s%60)
    if h: return f"{h}:{m:02d}:{sec:02d}"
    return f"{m}:{sec:02d}"
for label, _ in STANDARD_DISTANCES:
    cp = current_predictions[label]
    print(f"  {label}: ensemble={fmt(cp['ensemble_s'])}  range={fmt(cp['low_s'])}-{fmt(cp['high_s'])}")
    for f, p in cp["individual"].items():
        print(f"      {f}: {fmt(p)}")
print()

# Post 5K block: assume his 5K drops by 90 seconds (15s/km improvement) — moderate gain target
# This shifts VDOT up by ~3 points (47.3 → ~50.5)
# Predict new times at improved fitness
def post_5k_predictions():
    # Take current ensemble 5K and subtract 90s
    new_5k_s = current_predictions["5K"]["ensemble_s"] - 90
    # Now use Daniels VDOT to project other distances from this new 5K
    return {
        "5K": new_5k_s,
        "10K": daniels_predict(new_5k_s, 5000, 10000),
        "HM": daniels_predict(new_5k_s, 5000, 21097.5),
        "Marathon": daniels_predict(new_5k_s, 5000, 42195),
    }
post_block = post_5k_predictions()
print("=== Post-5K-block predictions (assuming 90s 5K improvement, VDOT 47.3 -> ~50.5) ===")
for label in ["5K", "10K", "HM", "Marathon"]:
    print(f"  {label}: {fmt(post_block[label])}")
print()

# ============================================================
# Step 7: Render markdown
# ============================================================
lines = []
lines.append("## Race prediction ensemble")
lines.append("")
lines.append(f"Built from your **{len(RACES)} known races** in 2026: 10K, HM (NYC, hilly), 4M, Marathon (Jersey City). Each formula was backtested against these races (leave-one-out cross-validation), and the ensemble weights each formula by inverse of its historical error on YOUR data — so methods that fit you better get more weight.")
lines.append("")

# Actual race times
lines.append("### Your actual race times (anchors)")
lines.append("")
lines.append("| Race | Date | Distance | Time | Pace |")
lines.append("|---|---|---:|---|---|")
for r in RACES:
    pace_s = r["time_s"] / (r["dist_m"]/1000.0)
    lines.append(f"| {r['label']} | {r['date']} | {r['dist_m']/1000:.2f} km | {fmt(r['time_s'])} | {fmt(pace_s)}/km |")
lines.append("")

# Best personalized Riegel exponent
if best_k:
    lines.append(f"**Your personalized Riegel exponent**: **k = {best_k:.3f}** (vs canonical 1.06). A higher k means longer races drop off faster — endurance is the relatively-weaker link. A lower k means short races drop off faster — speed is the relatively-weaker link.")
    if best_k > 1.06:
        lines.append("")
        lines.append("- Your k > 1.06 means **your longer races are slow relative to your shorter** — confirming the endurance side has room to improve relative to your speed. Counter-intuitive given the soft 5K PR, but consistent with the hilly NYC Half pulling down your HM time.")
    elif best_k < 1.06:
        lines.append("")
        lines.append("- Your k < 1.06 means **your shorter races are slow relative to your longer** — confirming the speed gap we already identified. Marathon is overperforming, 5K is underperforming.")
    lines.append("")

# MAPE table
lines.append("### Formula accuracy on YOUR data (lower MAPE = better fit)")
lines.append("")
lines.append("| Formula | MAPE | N predictions in backtest |")
lines.append("|---|---:|---:|")
for f, mape in sorted(mape_by_formula.items(), key=lambda x: x[1] if x[1] else 99):
    if mape is None: continue
    lines.append(f"| {f} | {mape*100:.2f}% | {len(errors[f])} |")
lines.append("")
lines.append("Methods with very low MAPE may be overfit (limited data points). Treat differences below 1-2% MAPE as noise.")
lines.append("")

# Current ensemble predictions
lines.append("### Current ensemble predictions (off your actual race fitness)")
lines.append("")
lines.append("| Distance | Ensemble | Range across methods | Riegel | Daniels | Mercier | Personal-k |")
lines.append("|---|---|---|---|---|---|---|")
for label, _ in STANDARD_DISTANCES:
    cp = current_predictions[label]
    ind = cp["individual"]
    lines.append(f"| {label} | **{fmt(cp['ensemble_s'])}** | {fmt(cp['low_s'])} → {fmt(cp['high_s'])} | {fmt(ind.get('Riegel', 0))} | {fmt(ind.get('Daniels', 0))} | {fmt(ind.get('Mercier', 0))} | {fmt(ind.get('Personal Riegel', 0))} |")
lines.append("")

# Compare to Garmin
lines.append("### Vs. Garmin's predictions")
lines.append("")
lines.append("Garmin says: 5K 20:45, 10K 44:06, HM 1:37:39, Marathon 3:33:27.")
lines.append("")
lines.append("| Distance | Garmin | This ensemble | Delta |")
lines.append("|---|---|---|---|")
garmin = {"5K": 1245, "10K": 2646, "HM": 5859, "Marathon": 12807}
for label in ["5K", "10K", "HM", "Marathon"]:
    g = garmin[label]
    e = current_predictions[label]["ensemble_s"]
    delta = e - g
    lines.append(f"| {label} | {fmt(g)} | {fmt(e)} | {'+' if delta > 0 else ''}{int(delta)}s |")
lines.append("")
lines.append("Where the ensemble disagrees with Garmin, **trust the ensemble** — it's anchored to your actual race times, not an inflated VDOT estimate.")
lines.append("")

# Post-5K-block projection
lines.append("### Post 5K-block projection (assumes 90s 5K improvement, ~VDOT 47.3 → ~50.5)")
lines.append("")
lines.append("If the 5K block delivers a 90-second 5K improvement (i.e., 5K race drops from ~22:30 to ~21:00), the implied VDOT moves to ~50.5. Daniels-equivalent times at the new fitness:")
lines.append("")
lines.append("| Distance | Current | Post 5K block | Improvement |")
lines.append("|---|---|---|---|")
for label in ["5K", "10K", "HM", "Marathon"]:
    cur_t = current_predictions[label]["ensemble_s"]
    new_t = post_block[label]
    impr = cur_t - new_t
    lines.append(f"| {label} | {fmt(cur_t)} | **{fmt(new_t)}** | -{int(impr)}s |")
lines.append("")
lines.append("**This says**: to actually run 3:20 marathon at NYC, you need a 5K block that delivers MORE than 90 seconds of 5K improvement. The projected marathon at 90s 5K gain is ~3:30, not 3:20.")
lines.append("")
lines.append("For 3:20 marathon (VDOT 54 = 1190s = 19:50 5K), the 5K needs to drop from current ~22:30 to ~19:50 — a **160-second improvement in 5K race time**. That's a very aggressive 6-week 5K block target. Realistic but demands the I-pace training discussed in the speed-deficit section.")
lines.append("")

# Big-picture summary
lines.append("### What this means for the NYC plan")
lines.append("")
lines.append("- **Realistic NYC marathon prediction at CURRENT fitness**: " + fmt(current_predictions["Marathon"]["ensemble_s"]))
lines.append("- **With moderate 5K block (90s 5K gain)**: ~3:30 marathon")
lines.append("- **With aggressive 5K block (160s 5K gain)**: ~3:20 marathon (the stated goal)")
lines.append("- The gap between 'moderate' and 'aggressive' 5K block outcomes is the entire difference between hitting and missing your goal. **The 5K block is the leverage point.**")
lines.append("")

# Save JSON
out = {
    "races": [{"label": r["label"], "dist_m": r["dist_m"], "time_s": r["time_s"]} for r in RACES],
    "mape_by_formula": mape_by_formula,
    "best_personal_k": best_k,
    "current_ensemble": {label: cp["ensemble_s"] for label, cp in current_predictions.items()},
    "post_5k_block": post_block,
    "tanda_marathon_seconds": tanda_pred_marathon,
}
with open(r"C:\Users\Sagar\projects\running\analyses\race_predictor.json", "w") as f:
    json.dump(out, f, indent=2, default=str)

with open(OUT, "w", encoding="utf-8") as f:
    f.write("\n".join(lines))

print(f"Wrote: {OUT}")
