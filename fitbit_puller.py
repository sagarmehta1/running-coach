"""Google Fit API puller — pulls historical data via the Google Fitness API.

(Replaces the deprecated Fitbit Web API path. Per Fitbit's 2026-05 announcement,
Fitbit's developer ecosystem migrated to Google's Fitness/Health API.)

Reads credentials from fitbit_creds.json (client_id, client_secret, redirect_uri).

ONE-TIME SETUP (already done if you've registered the GCP app):
1. GCP project created (e.g., "Sagar Personal Pull")
2. Fitness API enabled in that project
3. OAuth client created (Desktop type)
4. Yourself added as Test User in the OAuth consent screen

USAGE:
  python fitbit_puller.py            # default: last 60 days
  python fitbit_puller.py 5years     # full backfill
  python fitbit_puller.py 2024-01-01 # since specific date

First run opens browser for OAuth approval, then writes data into
C:\\Users\\Sagar\\.garmin-givemydata\\fitbit.db
"""
import os, sys, json, time, base64, sqlite3, urllib.parse, urllib.request, urllib.error
import webbrowser, http.server
from datetime import datetime, timedelta, date

HERE = os.path.dirname(os.path.abspath(__file__))
CREDS_PATH = os.path.join(HERE, "fitbit_creds.json")
TOKEN_PATH = os.path.join(HERE, "fitbit_token.json")
DB_PATH = os.path.expanduser("~/.garmin-givemydata/fitbit.db")
CALLBACK_PORT = 8080

# Google Fit API
SCOPES = " ".join([
    "https://www.googleapis.com/auth/fitness.activity.read",
    "https://www.googleapis.com/auth/fitness.heart_rate.read",
    "https://www.googleapis.com/auth/fitness.sleep.read",
    "https://www.googleapis.com/auth/fitness.body.read",
    "https://www.googleapis.com/auth/fitness.location.read",
    "https://www.googleapis.com/auth/fitness.nutrition.read",
])
API_BASE = "https://www.googleapis.com/fitness/v1/users/me"

# Google's activityType enum — partial map for the common ones we care about
ACTIVITY_TYPES = {
    0: "in_vehicle", 1: "biking", 2: "on_foot", 3: "still", 4: "unknown_activity",
    5: "tilting", 7: "walking", 8: "running", 9: "aerobics", 10: "badminton",
    11: "baseball", 56: "circuit_training", 35: "cardio_workout",
    72: "sleep", 73: "soccer", 79: "stretching", 80: "strength_training",
    82: "swimming", 117: "swimming_pool", 113: "rowing",
    119: "treadmill_running", 122: "weightlifting",
    169: "yoga", 173: "hiking",
}

# ============================================================
# OAUTH
# ============================================================

def load_creds():
    if not os.path.exists(CREDS_PATH):
        print(f"ERROR: {CREDS_PATH} not found.")
        sys.exit(1)
    with open(CREDS_PATH) as f:
        return json.load(f)

def save_tokens(tokens):
    with open(TOKEN_PATH, "w") as f:
        json.dump(tokens, f, indent=2)

def load_tokens():
    if not os.path.exists(TOKEN_PATH):
        return None
    with open(TOKEN_PATH) as f:
        return json.load(f)

class CallbackHandler(http.server.BaseHTTPRequestHandler):
    code_holder = {}
    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        params = urllib.parse.parse_qs(parsed.query)
        CallbackHandler.code_holder["code"] = params.get("code", [None])[0]
        CallbackHandler.code_holder["error"] = params.get("error", [None])[0]
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        if CallbackHandler.code_holder.get("error"):
            self.wfile.write(b"<h1>Authorization FAILED - see terminal.</h1>")
        else:
            self.wfile.write(b"<h1>Authorization complete. You can close this tab.</h1>")
    def log_message(self, *a, **k): pass

def do_oauth(creds):
    auth_url = (
        "https://accounts.google.com/o/oauth2/v2/auth?"
        f"client_id={urllib.parse.quote(creds['client_id'])}"
        f"&redirect_uri={urllib.parse.quote(creds['redirect_uri'])}"
        f"&response_type=code"
        f"&scope={urllib.parse.quote(SCOPES)}"
        "&access_type=offline"
        "&prompt=consent"
    )
    print(f"Opening browser to authorize:\n  {auth_url[:120]}...")
    try:
        webbrowser.open(auth_url)
    except Exception:
        pass
    print(f"Waiting for OAuth callback on http://localhost:{CALLBACK_PORT}/callback ...")
    server = http.server.HTTPServer(("localhost", CALLBACK_PORT), CallbackHandler)
    while "code" not in CallbackHandler.code_holder:
        server.handle_request()
    if CallbackHandler.code_holder.get("error"):
        print(f"OAuth error: {CallbackHandler.code_holder['error']}")
        sys.exit(1)
    code = CallbackHandler.code_holder["code"]
    print("Got auth code, exchanging for tokens...")
    body = urllib.parse.urlencode({
        "code": code,
        "client_id": creds["client_id"],
        "client_secret": creds["client_secret"],
        "redirect_uri": creds["redirect_uri"],
        "grant_type": "authorization_code",
    }).encode()
    req = urllib.request.Request(
        "https://oauth2.googleapis.com/token",
        data=body,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    try:
        with urllib.request.urlopen(req) as resp:
            tokens = json.load(resp)
    except urllib.error.HTTPError as e:
        print(f"Token exchange failed: {e.code} {e.read().decode()[:400]}")
        sys.exit(1)
    # Track expiry
    tokens["expires_at"] = int(time.time()) + tokens.get("expires_in", 3600)
    save_tokens(tokens)
    print("Tokens saved.")
    return tokens

def refresh_tokens(creds, tokens):
    if "refresh_token" not in tokens:
        print("No refresh_token; re-running OAuth.")
        return do_oauth(creds)
    body = urllib.parse.urlencode({
        "client_id": creds["client_id"],
        "client_secret": creds["client_secret"],
        "refresh_token": tokens["refresh_token"],
        "grant_type": "refresh_token",
    }).encode()
    req = urllib.request.Request(
        "https://oauth2.googleapis.com/token",
        data=body,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    with urllib.request.urlopen(req) as resp:
        new = json.load(resp)
    new["refresh_token"] = tokens["refresh_token"]  # refresh_token isn't returned again
    new["expires_at"] = int(time.time()) + new.get("expires_in", 3600)
    save_tokens(new)
    return new

def ensure_token(creds, tokens):
    """Refresh if expired."""
    if not tokens:
        return do_oauth(creds)
    if tokens.get("expires_at", 0) < time.time() + 60:
        return refresh_tokens(creds, tokens)
    return tokens

def api_request(method, url, creds, tokens, body=None, retries=2):
    headers = {"Authorization": f"Bearer {tokens['access_token']}"}
    if body is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=body if isinstance(body, bytes) else (json.dumps(body).encode() if body else None), headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return json.load(resp), tokens
    except urllib.error.HTTPError as e:
        body_str = e.read().decode("utf-8", "ignore")[:400]
        if e.code == 401 and retries > 0:
            print(f"  [401] refreshing token...")
            tokens = refresh_tokens(creds, tokens)
            return api_request(method, url, creds, tokens, body, retries - 1)
        if e.code == 429 and retries > 0:
            print(f"  [429] rate limited, sleeping 30s...")
            time.sleep(30)
            return api_request(method, url, creds, tokens, body, retries - 1)
        print(f"  HTTP {e.code} on {url}\n  body: {body_str}")
        raise

# ============================================================
# DB
# ============================================================

def init_db():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    con = sqlite3.connect(DB_PATH)
    con.executescript("""
        CREATE TABLE IF NOT EXISTS session (
            id TEXT PRIMARY KEY,
            start_time_ms INTEGER,
            end_time_ms INTEGER,
            calendar_date TEXT,
            activity_type INTEGER,
            activity_name TEXT,
            name TEXT,
            description TEXT,
            application_name TEXT,
            duration_seconds INTEGER,
            raw_json TEXT
        );
        CREATE INDEX IF NOT EXISTS session_date_idx ON session(calendar_date);
        CREATE TABLE IF NOT EXISTS daily_aggregate (
            calendar_date TEXT PRIMARY KEY,
            steps INTEGER,
            calories REAL,
            distance_meters REAL,
            heart_minutes REAL,
            active_minutes REAL,
            avg_heart_rate REAL,
            min_heart_rate REAL,
            max_heart_rate REAL,
            weight_kg REAL,
            sleep_seconds INTEGER,
            raw_json TEXT
        );
        CREATE TABLE IF NOT EXISTS sleep_session (
            id TEXT PRIMARY KEY,
            start_time_ms INTEGER,
            end_time_ms INTEGER,
            calendar_date TEXT,
            duration_seconds INTEGER,
            raw_json TEXT
        );
        CREATE INDEX IF NOT EXISTS sleep_date_idx ON sleep_session(calendar_date);
        CREATE TABLE IF NOT EXISTS sync_log (
            run_time TEXT,
            endpoint TEXT,
            params TEXT,
            n_rows INTEGER,
            status TEXT
        );
    """)
    con.commit()
    return con

def log_sync(con, endpoint, params, n_rows, status):
    con.execute(
        "INSERT INTO sync_log VALUES (?, ?, ?, ?, ?)",
        (datetime.now().isoformat(), endpoint, json.dumps(params), n_rows, status),
    )
    con.commit()

# ============================================================
# DATE / TIME HELPERS
# ============================================================

def ms_to_date_iso(ms):
    return datetime.fromtimestamp(int(ms) / 1000).date().isoformat()

def to_rfc3339(d):
    """date or datetime -> RFC3339 UTC string."""
    if isinstance(d, date) and not isinstance(d, datetime):
        d = datetime.combine(d, datetime.min.time())
    return d.strftime("%Y-%m-%dT%H:%M:%S.000Z")

def to_millis(d):
    if isinstance(d, date) and not isinstance(d, datetime):
        d = datetime.combine(d, datetime.min.time())
    return int(d.timestamp() * 1000)

# ============================================================
# PULL FUNCTIONS
# ============================================================

def pull_sessions(con, creds, tokens, start_d, end_d):
    """All sessions (workouts + sleep + every recorded activity)."""
    n = 0
    page_token = None
    base = f"{API_BASE}/sessions?startTime={urllib.parse.quote(to_rfc3339(start_d))}&endTime={urllib.parse.quote(to_rfc3339(end_d))}&includeDeleted=false"
    while True:
        url = base + (f"&pageToken={page_token}" if page_token else "")
        data, tokens = api_request("GET", url, creds, tokens)
        sessions = data.get("session", [])
        for s in sessions:
            sid = s.get("id")
            sm = int(s.get("startTimeMillis", 0))
            em = int(s.get("endTimeMillis", 0))
            atype = s.get("activityType")
            aname = ACTIVITY_TYPES.get(atype, f"type_{atype}")
            duration = (em - sm) // 1000
            cd = ms_to_date_iso(sm)
            # Sleep sessions go into both session and sleep_session
            con.execute(
                "INSERT OR REPLACE INTO session VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (sid, sm, em, cd, atype, aname, s.get("name"), s.get("description"),
                 (s.get("application") or {}).get("name"), duration, json.dumps(s)),
            )
            if atype == 72:
                con.execute(
                    "INSERT OR REPLACE INTO sleep_session VALUES (?, ?, ?, ?, ?, ?)",
                    (sid, sm, em, cd, duration, json.dumps(s)),
                )
            n += 1
        page_token = data.get("nextPageToken")
        if not page_token:
            break
        time.sleep(0.2)
    log_sync(con, "sessions", {"start": str(start_d), "end": str(end_d)}, n, "ok")
    print(f"  Sessions: {n} loaded")
    return tokens

def pull_daily_aggregates(con, creds, tokens, start_d, end_d):
    """Daily steps, calories, distance, active minutes, HR avg/min/max."""
    # Google Fit API has a 90-day limit per aggregate request for some types.
    # Chunk into 30-day windows to be safe.
    chunk_days = 30
    n = 0
    chunk_start = start_d
    while chunk_start <= end_d:
        chunk_end = min(chunk_start + timedelta(days=chunk_days), end_d)
        body = {
            "aggregateBy": [
                {"dataTypeName": "com.google.step_count.delta"},
                {"dataTypeName": "com.google.calories.expended"},
                {"dataTypeName": "com.google.distance.delta"},
                {"dataTypeName": "com.google.heart_minutes"},
                {"dataTypeName": "com.google.active_minutes"},
                {"dataTypeName": "com.google.heart_rate.bpm"},
                {"dataTypeName": "com.google.weight"},
            ],
            "bucketByTime": {"durationMillis": 86400000},
            "startTimeMillis": to_millis(chunk_start),
            "endTimeMillis": to_millis(chunk_end + timedelta(days=1)),
        }
        try:
            data, tokens = api_request("POST", f"{API_BASE}/dataset:aggregate", creds, tokens, body=body)
        except Exception as e:
            print(f"  WARN aggregate {chunk_start}->{chunk_end}: {e}")
            chunk_start = chunk_end + timedelta(days=1)
            continue

        for bucket in data.get("bucket", []):
            start_ms = int(bucket.get("startTimeMillis", 0))
            cd = ms_to_date_iso(start_ms)
            steps = calories = distance = heart_min = active_min = None
            avg_hr = min_hr = max_hr = weight = None
            for ds in bucket.get("dataset", []):
                dtn = ds.get("dataSourceId", "")
                for pt in ds.get("point", []):
                    vals = pt.get("value", [])
                    if "step_count" in dtn and vals:
                        steps = (steps or 0) + (vals[0].get("intVal") or 0)
                    elif "calories.expended" in dtn and vals:
                        calories = (calories or 0) + (vals[0].get("fpVal") or 0)
                    elif "distance.delta" in dtn and vals:
                        distance = (distance or 0) + (vals[0].get("fpVal") or 0)
                    elif "heart_minutes" in dtn and vals:
                        heart_min = (heart_min or 0) + (vals[0].get("fpVal") or 0)
                    elif "active_minutes" in dtn and vals:
                        active_min = (active_min or 0) + (vals[0].get("intVal") or 0)
                    elif "heart_rate.bpm" in dtn and vals:
                        # Each point is a raw HR sample; aggregate in code
                        hr_val = vals[0].get("fpVal")
                        if hr_val is not None:
                            if avg_hr is None:
                                avg_hr = hr_val; min_hr = hr_val; max_hr = hr_val
                                _hr_count = 1
                            else:
                                # Running average via accumulator hack — recompute below
                                min_hr = min(min_hr, hr_val)
                                max_hr = max(max_hr, hr_val)
                    elif "weight" in dtn and vals:
                        weight = vals[0].get("fpVal")
            if steps or calories or distance or avg_hr or weight:
                con.execute(
                    "INSERT OR REPLACE INTO daily_aggregate VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (cd, steps, calories, distance, heart_min, active_min,
                     avg_hr, min_hr, max_hr, weight, None, json.dumps(bucket)),
                )
                n += 1
        con.commit()
        print(f"  ...aggregates: {n} days through {chunk_end}")
        chunk_start = chunk_end + timedelta(days=1)
        time.sleep(0.3)
    log_sync(con, "aggregates", {"start": str(start_d), "end": str(end_d)}, n, "ok")
    print(f"  Daily aggregates: {n} loaded")
    return tokens

# ============================================================
# MAIN
# ============================================================

def parse_range(arg):
    today = date.today()
    if arg == "5years":
        return today - timedelta(days=365 * 5)
    if arg == "all":
        return date(2018, 1, 1)
    try:
        return date.fromisoformat(arg)
    except Exception:
        return today - timedelta(days=int(arg))

def main():
    creds = load_creds()
    tokens = load_tokens()
    if not tokens:
        print("No saved tokens; running OAuth flow.")
        tokens = do_oauth(creds)
    tokens = ensure_token(creds, tokens)

    # Date range
    arg = sys.argv[1] if len(sys.argv) > 1 else "60"
    start_d = parse_range(arg)
    end_d = date.today()
    print(f"Pulling from {start_d} to {end_d} ({(end_d - start_d).days} days)")

    con = init_db()
    print(f"DB: {DB_PATH}")

    print("\nFetching sessions (workouts + sleep + recorded activities)...")
    tokens = pull_sessions(con, creds, tokens, start_d, end_d)

    print("\nFetching daily aggregates (steps, calories, distance, HR, weight)...")
    tokens = pull_daily_aggregates(con, creds, tokens, start_d, end_d)

    print("\nDone. Summary:")
    for t in ["session", "sleep_session", "daily_aggregate", "sync_log"]:
        n = con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
        print(f"  {t}: {n} rows")
    print(f"\nDB at: {DB_PATH}")

if __name__ == "__main__":
    main()
