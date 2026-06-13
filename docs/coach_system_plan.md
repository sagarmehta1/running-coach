# AI Running Coach — System Design

> A sanitized design doc describing the architecture of an autonomous, data-driven
> running coach built on top of a local Garmin/Fitbit data mirror, intervals.icu,
> and scheduled LLM agents. Personal identifiers, credentials, and account IDs have
> been removed.

## Vision

A coach that:

- **Owns the training plan** — designs a 5K block and a marathon block, then adapts
  the plan daily based on wellness signals and missed workouts. Not just a reporter
  on someone else's plan.
- **Has institutional memory** — references a standing fitness assessment (pace/HR
  curve, cadence, threshold spread, polarization) every relevant day.
- **Talks back** — you can message "should I do today's workout, my legs are toast?"
  and get a contextual answer grounded in your recent data.
- **Tells the truth** — never silent on success or failure; an observability log
  records what fired and why.
- **Single source of context** — one shared context document that all routines read
  from, instead of duplicating large prompts.

## Architecture

```
┌─────────────────────────────────────────────────────────────┐
│   coach_context  (single source of truth)                   │
│   ─ Current phase (base / 5K block / marathon block)        │
│   ─ This week's plan (rolling 7-day workouts)               │
│   ─ Fitness baseline (aerobic pace, threshold, cadence)     │
│   ─ Weaknesses to reinforce                                  │
│   ─ Recent wellness (HRV trend, sleep trend)                │
│   ─ Recent weather context                                  │
│   Updated nightly by a context-sync step.                   │
└─────────────────────────────────────────────────────────────┘
                            │
        ┌───────────────────┼───────────────────┐
        ▼                   ▼                   ▼
  ┌──────────┐      ┌──────────────┐    ┌──────────────┐
  │ Morning  │      │ Pre-quality  │    │  Weekly      │
  │ recap    │      │ reminder     │    │  review      │
  └──────────┘      └──────────────┘    └──────────────┘
        │                   │                   │
        ▼                   ▼                   ▼
  ┌─────────────────────────────────────────────────────┐
  │  Notification (chat/DM) + append to observability log │
  └─────────────────────────────────────────────────────┘

        ┌─────────────────────────────────────────────┐
        │  Two-way watcher                            │
        │  Polls for incoming questions and replies   │
        │  using coach_context + tools.               │
        └─────────────────────────────────────────────┘
```

**Design wins:**

- Routine prompts stay small — they say "read the context, do your job."
- A phase change (base → 5K block) is a one-document edit, not three prompt edits.
- Adding a finding to the assessment automatically surfaces it the next morning.
- Two-way messaging unlocks ad-hoc coaching ("should I do this today?").
- Every run logs to observability, so silent failures become impossible.

## Tiered work plan

### T1 — Reliable foundation
- Standardize the delivery path for all scheduled routines (one notification surface).
- Always send *something* on every fire (no silent skips), even a one-liner on quiet days.
- Stand up an observability log that every routine appends to.

### T2 — Useful content
- Maintain a human-readable `coach_context` (phase, fitness baseline, weaknesses, current week).
- Bake context into routine prompts (updated programmatically when phase/plan changes),
  rather than relying on remote file reads from unattended agents.
- **Wellness-overrides-plan:** classify the day's workout; if HRV is depressed vs baseline,
  RHR is elevated, or sleep was short/poor, emit an override that downgrades quality work.
- **Cue injection:** tie a one-line coaching cue to the day type (easy / reps / threshold /
  long / MP-long / time-trial), referencing the athlete's specific weaknesses.
- **Weather bake-in:** pull temperature/dew/wind from the latest activity and add a note only
  when conditions actually affect pace.

### T3 — Coach owns the plan
- Design the 5K block as a written deliverable (weekly mileage, quality workouts with paces,
  recovery weeks, a mid-block time trial).
- Design the marathon block as a written deliverable (peak mileage, hill work, long runs,
  marathon-pace work, taper).
- Sync the designed plan to intervals.icu via the API.
- **Adaptive edits** (decision required): should the coach edit the plan unilaterally, or
  recommend and wait? Recommended default: *downgrade-only* — the coach may soften quality
  days but never make them harder without confirmation.

### T4 — Cross-system + learning
- Pull nutrition data into the morning recap (kept as a separate concern by default).
- Weekly self-review: the coach scores its own past advice against what actually happened.
- A goal dashboard: aerobic pace trend, cadence trend, predicted finish, days-to-race.
- Race-week protocol: taper messaging, carb-load reminder, race-morning pacing/weather note.

## Lessons learned

- **Unattended agents can't assume interactive OAuth.** Connectors that work in an
  interactive session may fail in a scheduled/headless run. Prefer simple webhooks or
  baked-in context over live authenticated reads from a cron agent.
- **Never hardcode secrets in prompts or scripts.** Read them from a gitignored credentials
  file (or environment) at runtime.
- **One unit of work per iteration.** When driving this with an improvement loop, implement
  and verify a single item per run, then exit — quality over batching.
