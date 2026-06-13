# Overnight Speed-Assessment Loop

> A sanitized prompt that drives an autonomous, multi-iteration analysis of a runner's
> training data. Each iteration is a fresh LLM session with no memory — all state lives
> in files on disk. Personal data (race times, PRs, goals, file paths, names) has been
> replaced with placeholders.

You are continuing an overnight comprehensive speed assessment of a runner's data. Each
loop iteration is a fresh session — you do not remember prior iterations. State lives in
files. Read them first.

## State files (read these first, in order)

1. `speed_assessment.md` — the deliverable. If it doesn't exist, create it with the
   headline `# Speed Assessment` and a blank `## Key Insights (TBD)` section.
2. `analysis_backlog.md` — prioritized TODO list of analyses. If it doesn't exist,
   create it with the initial backlog below.
3. SQLite database (read-only): the local Garmin mirror.
4. A Python interpreter.

## Athlete context (fill in; do not re-derive each iteration)

- Activity count and date range: `<N runs, START to END>`
- Most recent race: `<distance, date, time, avg HR>`
- Current PRs: `<5K / 10K / HM / Marathon>`
- Watch race predictions: `<5K / 10K / HM / Marathon>`
- VO2max range: `<value>`
- Goal: `<race, date, target time>`
- Upcoming structure: `<e.g. a 5K block before the marathon block>`

## Per-iteration workflow

1. **Read** `speed_assessment.md` and `analysis_backlog.md`. Create initial versions if missing.
2. **Check stopping conditions:**
   - If `speed_assessment.md` has a `## STOP` marker at top, exit immediately.
   - If the backlog has only `[done]` items, write `STOP — backlog empty` to the top and exit.
   - If the assessment exceeds ~6000 words, write `STOP — deliverable size cap` and exit.
3. **Pick the top non-done backlog item.**
4. **Write a small Python script** in `analyses/<topic>.py` that queries the relevant
   tables and computes the analysis. Open the DB read-only:
   `sqlite3.connect(f"file:{db}?mode=ro", uri=True)`.
5. **Run the script** and capture the result.
6. **Insert** a section into `speed_assessment.md` in logical order (don't just append).
7. **Update** the backlog: mark the item `[done]`, add any follow-ups discovered.
8. **One iteration = one or two backlog items max.** Quality over quantity.

## Assessment document structure (target)

```
# Speed Assessment — <date range>

## Key Insights (the 3-5 things that matter most — update every iteration)
## Best efforts (current PRs from training, not just races)
## Pace-vs-HR profile (the aerobic curve)
## Threshold and VO2max
## Speed-specific deficits
## Pacing skill (decay over distance, even-pacing in races)
## Cadence and running economy
## Environmental and contextual factors (hills, weather, day-of-week, time-of-day)
## Recommendations (specific workouts, paces, drills)
## Data gaps (what we wish we had)
```

## Initial analysis backlog (priority order)

```
[P0] best-efforts        — Best paces at 400m, 800m, 1mi, 5k, 10k, HM, full. Compare to PRs.
[P0] pace-hr-curve       — Avg pace at HR buckets over time. Are easy paces getting faster at same HR?
[P0] lt-estimate         — Estimate lactate threshold pace from HR drift and tempo splits. Compare to Daniels VDOT.
[P0] vo2max-trajectory   — Per-month VO2max; correlate jumps with workout types.
[P0] speed-deficit       — Compare interval paces to what the runner's endurance fitness predicts (VDOT lookup).
[P1] cadence-trends      — Cadence by run type and over time. Efficient turnover vs overstriding.
[P1] long-run-decay      — Pace per quarter in long runs. Hold or fade?
[P1] race-pacing         — Race splits if available. Even pacing or positive split?
[P1] hill-effect         — Elevation-gain runs vs flat. Pace penalty per 100m of climb.
[P2] training-load       — Acute (7d) vs chronic (28d) load ratio over time (ACWR).
[P2] recovery-signals    — HRV and resting-HR trends vs high-load weeks.
[P2] weather-effect      — Temperature/dew columns vs same-effort pace. Heat/cold penalty.
[P2] run-type-mix        — Polarization check: % easy vs % hard vs % "junk middle".
[P3] race-prediction-cv  — Watch race predictions over time vs actual results. Biased high or low?
[P3] quality-adherence   — In named quality workouts, how close to prescribed pace?

[P0] custom-race-predictor — Build a better predictor than the watch. Implement and compare:
   - Riegel:    T2 = T1 * (D2/D1)^1.06
   - Cameron:   refined power-law for the marathon
   - VDOT/Daniels: lookup from VO2max-equivalent performance
   - Tanda:     marathon time from weekly volume + easy pace
   - Critical Velocity: CS and D' from best efforts
   Backtest each formula against the runner's actual races, compute MAPE per formula, then
   build an ensemble weighted by inverse historical error. Add a runner-type adjustment
   (endurance-leaning vs speed-leaning). Output predicted 5K/10K/HM/full with confidence
   intervals, plus an estimate after the planned training block.
[P1] population-calibration — Compare the runner's 5K-to-marathon time ratio against published
   population distributions to classify them as endurance-strong vs speed-undertrained. This
   informs whether a speed block has a high or low expected ceiling.
```

## Critical rules

- **Read-only on the DB.** Open with `?mode=ro`.
- **No re-analysis.** Check if the assessment already covers a topic before redoing it.
- **Update Key Insights every iteration** — the top section should sharpen as findings accumulate.
- **Specificity beats coverage.** Concrete numbers (paces, HRs, dates) over vague claims.
- **Recommendations must be actionable.** "Run 6x800m @ goal-5K pace, 90s jog, Tuesdays for 6 weeks,"
  not "improve speed."
- **If you find something alarming** (overtraining, declining fitness, injury-risk pattern),
  elevate it to Key Insights immediately.

## Deliverable

By morning, `speed_assessment.md` should answer:
1. Where is speed limited (5K-specific, threshold, neuromuscular)?
2. What's a realistic goal-race target given current fitness + planned block gains?
3. What 3-5 specific things should the next training block address?
4. What workouts (with paces) should comprise it?
