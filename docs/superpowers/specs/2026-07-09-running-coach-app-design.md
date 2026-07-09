# running-coach app — v1 design

**Date:** 2026-07-09
**Status:** Approved (brainstorming session, branched "running-coach" session)
**Scope:** Productionize the personal running-coach toolkit into an iOS app shareable with friends (Apple Watch + Garmin), friends-only scale.

## Product decisions (locked)

| Decision | Choice |
|---|---|
| Vision | Full system eventually (coach + analytics + plans); v1 is the deterministic coach slice |
| Scale | Friends only, ~5–20 users, invite-only via TestFlight |
| Data ingestion | Strava OAuth (covers Apple Watch, Garmin, Coros, etc.); wellness data (sleep/HRV) deferred to v2 |
| Client | Expo / React Native iOS app; EAS cloud builds (Windows dev machine); TestFlight distribution |
| Backend | Next.js API routes on Vercel + Neon Postgres + Clerk auth |
| Coach v1 | Goal race → generated structured plan → deterministic adaptation rules → "Today" screen. **No LLM anywhere in v1.** |
| LLM policy | v2 chat uses Vercel AI SDK with swappable provider, defaulting to a free tier (Groq/Gemini); no Claude API dependency required |
| Existing Python repo | Stays untouched as the personal R&D lab; the app is a separate codebase (`running-coach-app`) |

## 1. Architecture

```
┌─────────────────┐        ┌──────────────────────────────┐
│  Expo iOS app    │  HTTPS │  Next.js on Vercel            │
│  (React Native)  │───────▶│  /api: auth, plan, today,     │
│  TestFlight      │        │  strava oauth + webhook       │
└─────────────────┘        └──────┬───────────────────────┘
                                   │
                    ┌──────────────┼──────────────┐
                    ▼              ▼              ▼
              Neon Postgres   Strava API     Clerk (auth)
```

- **Monorepo, two apps + one package**: `apps/mobile` (Expo), `apps/api` (Next.js, API-only), `packages/core` (shared types + the entire plan/adaptation engine as pure TypeScript, testable without either app).
- **Strava webhooks, not polling.** New activity → webhook → fetch + normalize + store → re-run adaptation for that user. Fallback pull-on-app-open sync covers missed webhooks.
- **Auth = Clerk** (free tier, Expo SDK), invite-only via email allowlist.
- **No cron, no background jobs, no LLM in v1** — request- and webhook-driven only.

## 2. Data model (Neon Postgres)

- `users` — Clerk id, name, units pref (mi/km), timezone
- `strava_connections` — encrypted tokens, athlete id, scope, last-sync cursor
- `activities` — normalized runs: date, distance, moving time, avg/max HR, splits JSON, source, raw payload JSON (kept for reprocessing)
- `fitness_profiles` — VDOT, training paces, weekly mileage baseline; recomputed on new data; history kept as rows (free trajectory data for v2 analytics)
- `plans` — goal race (date, distance, goal time), start date, status, generator params
- `planned_workouts` — one row per day: date, type, structure JSON (intervals.icu-style steps), target mileage, status (`planned/done/missed/adjusted`), `adjustment_note` (human-readable "why it changed" — surfaced on the Today screen)

Invariant: the adaptation engine only rewrites **future** `planned_workouts` rows. Past rows are closed out against actual activities (matched by date + distance tolerance); the match drives week-view checkmarks.

## 3. Plan engine (`packages/core`)

### Fitness estimation
- Best recent efforts from Strava history → VDOT (Daniels formulas, ported from the Python repo) → training paces (easy/MP/LT/interval).
- Weekly mileage baseline = median of last 6 weeks.
- Thin history (<4 runs in 8 weeks): fall back to onboarding questionnaire ("current comfortable weekly miles").

### Plan generation
- Original parameterized templates selected by (weeks to race, race distance, mileage baseline). 5K / 10K / half / marathon variants.
- **Flagship template: "Classic marathon build"** — 18-week three-mesocycle structure, midweek MLR, LT work early, VO2 sharpening late, MP-embedded long runs, recovery week every 3–4, 3-week taper. Offered in peak-mileage tiers (up to 55 / 55–70 / 70+ mi/wk).
- **Copyright constraint (hard requirement):** plans are generated from training *principles*; the engine must NOT embed or transcribe Pfitzinger's (or any book's) day-by-day tables. Acceptance test: a generated 18/55-tier plan laid beside the book's table reads as a cousin (same philosophy/shape), never a photocopy (same numbers on same days). Plans scale from the runner's actual baseline rather than assuming the template's week-1 mileage.
- Output: `planned_workouts` rows for every day of the plan.

### Adaptation rules (deterministic, ordered, single-pass, idempotent)

| Trigger | Rule |
|---|---|
| Missed workout | Don't stack. Long run gets first claim on rescheduling within the week; easy miles evaporate; quality slides one day only if ≥2 days remain before the next hard day |
| Ran >25% over plan, or unplanned quality | Trim next 1–2 days' mileage to hold the week within ±10% of target |
| Week trending >10% over/under by Thursday | Rebalance Fri–Sun; long run protected |
| Hard-day spacing violated | Enforce ≥1 easy/rest day between quality sessions; quality yields, easy days move |
| Manual edit (user swaps/moves a day) | Same rebalance pass runs after the edit |

Every fired rule writes `adjustment_note`. Re-processing the same event twice yields the same plan (no oscillation). v2's LLM chat sits **on top of** this engine (proposing the same operations), never replaces it.

## 4. App screens (v1 = 4)

1. **Today** — today's workout (structure, paces, HR guidance), `adjustment_note` if present, week strip (✓ done / ● today / ! key run), week mileage progress.
2. **Plan** — full plan, weeks collapsed; tap day for detail; long-press to move/swap (triggers rebalance).
3. **Log** — synced runs; tap for splits/HR (raw Strava data, no analysis in v1); unmatched runs show as "unassigned" with tap-to-link.
4. **Setup/Profile** — connect Strava, goal race form, units, computed paces with manual override.

Onboarding: TestFlight invite → Clerk sign-in → connect Strava → goal race + weeks → plan generated → Today. Target <5 minutes.

## 5. Error handling & edge cases

- Strava 401 → proactive token refresh; revoked access → "reconnect Strava" banner, never stale-data-as-current.
- Webhook loss → at-least-once assumption + pull-on-app-open reconciliation.
- Activity matching: date + distance tolerance; ambiguity (doubles, treadmill GPS, manual entries) → "unassigned" + manual link, never silent mis-credit.
- Non-run activities ignored in v1.
- Impossible plan requests (race too soon, distance vs. history mismatch) → clear refusal with an alternative suggestion, never a garbage plan.

## 6. Testing

- `packages/core` is pure functions → dense unit tests: golden-file tests per template tier; scenario tests per adaptation rule.
- Integration fixture: Sagar's own Strava export; the engine must prescribe something sane for a known runner. Sagar is user zero on TestFlight; the app must broadly agree with his live intervals.icu plan during dogfooding.
- API routes: happy-path + auth tests. Expo app: manual testing only at this scale.

## 7. Build sequence (each stage ends usable)

1. **Engine** — `packages/core`: fitness estimation, Classic marathon build generator, adaptation rules, unit-tested. No app.
2. **API + Strava** — Vercel deploy, Clerk, Strava OAuth + webhook → activities flowing for Sagar's account.
3. **App v0** — Expo Today + Plan screens → EAS → TestFlight → Sagar's phone; dogfood alongside live coaching.
4. **Friends** — Log + Setup, onboarding polish, invite 2–3 Apple Watch friends, iterate, widen.

## v2 parking lot (explicitly out of scope for v1)

Chat coach (Vercel AI SDK, free-model default), analytics dashboards (porting the Python analyses), wellness data via HealthKit, push notifications, Android, aggregator APIs (Terra/Rook).

## External prerequisites (owner: Sagar)

- Apple Developer Program enrollment ($99/yr) — required for TestFlight; enrollment can take 24–48h
- Strava API application (client id + secret) — strava.com/settings/api
- Expo/EAS account; Clerk account; Neon database — all free tier
- Vercel project (existing account)
- New GitHub repo `running-coach-app`
