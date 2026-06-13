# running-coach

A personal, data-driven running analytics and coaching toolkit. It mirrors Garmin (and
historical Fitbit) data into a local SQLite database, runs a battery of physiology
analyses on it, builds structured workouts, and pushes a training plan to
[intervals.icu](https://intervals.icu). On top of the data layer sits the design for an
autonomous LLM "coach" that adapts the plan to daily wellness signals.

> **Note on data & privacy.** This repository contains *tooling only*. All personal
> health data, credentials, computed reports, and the author's live training plan are
> kept local and are excluded via `.gitignore`. The scripts read from a local database
> and from credential files you supply yourself.

## What's here

### Data pipeline
- **`sync.ps1` / `sync_auto.ps1`** — wrappers around [`garmin-givemydata`](https://pypi.org/)
  that pull Garmin Connect history into a local SQLite mirror (interactive + scheduled).
- **`fitbit_puller.py`** — OAuth client that pulls Fitbit data via the Web API.
- **`fitbit_takeout_loader.py`** — loads a Fitbit "Takeout" export (minute-level HR, sleep,
  HRV, stress, steps, weight, etc.) into SQLite — useful for years of pre-Garmin history.
- **`schema.py` / `inspect.py` / `first20.py`** — quick DB schema and sanity-check helpers.

### Analyses (`analyses/`)
A self-contained suite of read-only analyses, each emitting a markdown report:

| Script | What it computes |
|---|---|
| `01_best_efforts.py` | Best paces at 400m → marathon from trackpoints |
| `02_pace_hr_curve.py` | Aerobic efficiency: pace at each HR bucket over time |
| `03_lt_estimate.py` | Lactate-threshold pace estimate vs Daniels VDOT |
| `04_speed_deficit.py` | Interval paces vs what endurance fitness predicts |
| `05_race_predictor.py` | Ensemble race predictor (Riegel / Cameron / VDOT / Tanda / CV) |
| `06_vo2max_trajectory.py` | Monthly VO2max trend |
| `07_hill_effect.py` | Pace penalty per 100m of climb |
| `08_cadence_trends.py` | Cadence by run type and over time |
| `09_run_mix_long_decay.py` | Polarization + long-run pace decay |
| `10_training_load.py` | Acute:chronic workload ratio (ACWR) |
| `11_weather_effect.py` | Heat/cold pace penalty |
| `12_training_readiness.py` | Custom daily readiness score from HRV/sleep/RHR/load |
| `13_sleep_regularity.py` | Sleep-regularity index |
| `14_intraday_wellness_portrait.py` | Intraday HR / stress / Body Battery |
| `15_longterm_hr_trajectory.py` | Multi-year resting-HR trajectory |
| `16_body_passport.py` | Full multi-year "body passport" across all signals |

### Workout programming
- **`examples/workout_builder.py`** — the workout "library": helper functions that emit
  intervals.icu-compatible workouts (easy/HR-capped, long, medium-long, VO2 intervals,
  lactate-threshold, marathon-pace, altitude-travel, rest) plus a sample week and the
  bulk-upsert push logic. Methodology follows Pfitzinger/Daniels principles.

### Coaching system design (`docs/`)
- **`docs/coach_system_plan.md`** — architecture of an autonomous coach: a single shared
  context document, scheduled morning/pre-quality/weekly routines, a wellness-overrides-plan
  rule, cue injection, and an observability log.
- **`docs/loop_prompt.md`** — the prompt that drives a multi-iteration, file-state-based
  overnight analysis loop (each iteration is a fresh session that picks the next backlog item).

## Setup

```bash
# 1. Python 3.11+ ; install the Garmin puller
pip install garmin-givemydata

# 2. Credentials (never committed — see .gitignore)
cp .intervals_credentials.example .intervals_credentials   # fill in API key + athlete id
cp fitbit_creds.json.example fitbit_creds.json             # optional, for Fitbit

# 3. Pull data into the local SQLite mirror
pwsh ./sync.ps1            # Garmin (interactive first run for login/MFA)
python fitbit_puller.py    # optional: Fitbit via API

# 4. Run an analysis
python analyses/02_pace_hr_curve.py

# 5. Preview the example workout plan
python examples/workout_builder.py --dry-run
```

Analyses open the database read-only (`?mode=ro`) and write only their own markdown/JSON
output (which is gitignored).

## Design notes

- **HR-governed easy days, pace-governed quality days.** Easy runs are capped by heart rate
  (pace is just an estimate); intervals/threshold/MP work uses pace targets.
- **Effort over pace at altitude.** Travel workouts relax the HR cap because altitude
  elevates HR at any pace.
- **Secrets live in gitignored files**, loaded at runtime — never hardcoded.
- **Read-only on the data.** Analyses never mutate the mirror.

## License

Personal project, shared for reference. No warranty. Not affiliated with Garmin, Fitbit,
or intervals.icu. Third-party copyrighted training material is **not** included.
