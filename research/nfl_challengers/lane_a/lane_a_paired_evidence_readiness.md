# Lane A Paired-Evidence Readiness Assessment

**Date:** October 12, 2026 · **Type:** research/analysis only — no code changed, no evaluation run.
**Subject:** the production MLB Lane A (independent, market-blind) moneyline pricer —
`artifacts/run_it_full.py` → `artifacts/free_models.py` MLB lane, with prepricing
adjustments from `sportsedge/prepricing/factor_ingestion.py` — and the strict paired
evaluator `sportsedge/backtest/strict_paired_oos.py` (#2077, `MLB_STRICT_PAIRED_OOS_V1`).

## Verdict in one paragraph

**No promotion-capable evidence run can execute today, and no retrospective design
survives the audit.** The strict contract needs three legs for the same games — Lane A
candidate, Elo existing, verified two-sided quote pair — under one frozen model SHA.
Historically, the quote leg fails on timestamps (SBR) and the candidate leg fails on
point-in-time inputs (probable-pitcher availability and the as-issued weather forecast
were never archived) plus the absence of any frozen pregame prediction record. Exactly
one path family remains: **live forward capture under a frozen SHA**, with the quote
leg sourced from DraftKings (browser) or — pending two owner rulings — from Kalshi.
Elo's measured result (worse aggregate Brier than the close on 2021–2025, diagnostic)
is evidence about Elo only; it neither promotes nor demotes Lane A. Lane A currently
has **no paired evidence of any kind**.

---

## 1. What the candidate actually consumes

Two classes of factor must not be conflated:

- **Priced inputs** (change `candidate_p` for the game-level ML row): fixture/team
  identity and scheduled first pitch; team-strength rating + recent form from prior
  completed games (`free_models.context_for`, bounded margin proxy); rest differential
  (`rest_diff_adj`); probable-pitcher adjustments (`home_pitcher_adj` /
  `away_pitcher_adj` from the probable starter's season ERA/IP/GS via the declared
  suppression formula); weather total adjustment (`weather_total_adj` from the
  forecast at first pitch, declared threshold table); static home advantage.
- **Audit-only factors** (recorded on every card, **zero pricing impact** in the
  current pricer): starting lineups (`PENDING_VALIDATION`), bullpen workload
  (`PENDING_VALIDATION`, no sample even fetched by the prepricing stage), park
  factors (`PENDING_VALIDATION`, harness-gated), umpire, Statcast,
  opponent-adjusted offense (all `NOT_WIRED`/`PENDING_VALIDATION`).

The audit below covers both classes, because the distinction decides what blocks:
an unreconstructible **audit-only** factor does not block evidence for the *current*
frozen pricer (it does not enter `candidate_p`); an unreconstructible **priced**
input blocks it outright. Any future pricer version that starts consuming an
audit-only factor is a new model SHA and restarts this audit for that factor.

## 2. Input-by-input point-in-time audit (historical games)

| # | Input | Priced? | PIT-reconstructible historically? | Source + timestamp evidence | Exact gap |
|---|-------|---------|-----------------------------------|-------------------------------|-----------|
| 1 | Fixture identity, teams, scheduled first pitch, venue | Yes (binding) | **YES** | MLB StatsAPI schedule: `gamePk`, team IDs, `gameDate` (second precision), venue. Schedules are published pregame facts. | None material. Postponements/re-scheduled starts must bind to the start in force at capture time. |
| 2 | Team-strength rating + recent form (prior completed games) | Yes | **YES, with a final-time edge condition** | ESPN team schedules / StatsAPI finals: prior game dates, start times, final scores — all final before the target game in the ordinary (previous-day) case. | A prior game that *started* before the target's first pitch but *finished* after the as-of instant (doubleheader game 1, extra innings, delays) is not proven final by its start time. Admissible reconstruction must verify actual final time (StatsAPI game feed play timestamps) or exclude such games from the training set. |
| 3 | Rest differential (days since each team's prior game) | Yes | **YES** | Same schedule sources as #2; rest is computed from prior game *dates*, which are pregame-known schedule facts. | Inherits the #2 edge condition only where the "prior game" is same-day. |
| 4 | **Probable-pitcher identity (both teams)** | Yes (critical; missing ⇒ `BLOCKED_PREPRICING_PITCHER_UNCONFIRMED`) | **NO** | StatsAPI `schedule?hydrate=probablePitcher` returns the designation as it stands **now**, retrospectively. The boxscore gives the *actual* starter — known only at/after first pitch, and different from the probable on scratches. | **No archived announcement/availability timestamp exists in any verified project source.** Nothing proves the retained designation was the one in force at a pregame as-of instant, or when it was set. This is the single hardest blocker (also the #2077 README's own warning). Partial exception: the Actions PIT archive (`evidence/mlb_pit_inputs`, data branch) has timestamped probable-pitcher observations for **228 gamePks from 2026-09-13 onward** — for those games only, availability at an observed instant is proven. It covers no earlier game and does not extend backward. |
| 5 | Pitcher season line as-of (ERA / IP / GS feeding the suppression formula) | Yes | **YES — conditional on #4** | StatsAPI pitching **game logs** (per-start date + line) or boxscores of prior starts: aggregate only starts with game date strictly before the target date (the method the repo's own prepricing harness used). Each prior start is a final, timestamped event. | The production live path fetches the *current* season line; used naively on a past game it leaks that pitcher's later starts. Only the date-filtered game-log reconstruction is admissible — a reconstruction procedure, not the live fetch. Useless without #4 (stats for the wrong identity are not evidence). |
| 6 | **Weather forecast at first pitch (wind, precip. probability)** | Yes | **NO** | Production consumes the Open-Meteo **live** forecast (or admitted archived evidence, `SPORTSEDGE_WEATHER_EVIDENCE_V1`, with `retrieved_at`). In historical mode the provider refuses by design: `AS_OF_HISTORICAL_WEATHER_UNAVAILABLE` → adjustment 0.0. | **No forecast-as-issued archive exists for MLB games in the project's sources** (the data-branch weather archives are CFB-only, Sep 2026). Substituting *realized* weather is lookahead — the code excludes it explicitly. A historical run therefore cannot reproduce the production candidate: zeroing the adjustment prices a different (historical-mode) model. |
| 7 | Venue / roof classification used by the weather path | Yes (gate for #6) | **YES** | Static venue identity from the schedule (#1); the indoor list is a declared static table in code. | Proves venue identity only; it does not cure #6 (retractable-roof *state* and the forecast itself remain unarchived). |
| 8 | Starting lineups | **No** (audit-only, zero impact) | NO — and not required | Pregame lineup cards were not archived historically; boxscore lineups are post-game facts. The Sep–Oct 2026 PIT archive (#4) includes lineup observations for its 228 gamePks. | Does **not** block the current pricer. Becomes a priced-input blocker the day any pricer version consumes lineups. |
| 9 | Bullpen state / trailing workload | **No** (audit-only, zero impact; `PENDING_VALIDATION`, zero pricing effect by standing rule) | Not required (workload itself would be YES) | Trailing reliever IP/pitches are computable from prior games' boxscores (final, timestamped events). | Does **not** block the current pricer. No availability/injury-state archive exists, but the current pricer consumes no bullpen state at all. |
| 10 | Park factors | **No** (audit-only; static HFA is what prices) | Not required | Park identity is static (#1); the regressed park module is harness-gated and not applied. | Does **not** block the current pricer. |
| 11 | Elo existing probability (`existing_p`) | Comparison leg | **YES** | Deterministic walk-forward over StatsAPI/ESPN finals strictly before first pitch — exactly the computation the capture CLI runs live and the 2021–2025 diagnostic ran retrospectively (11,201 games). | Inherits the #2 final-time edge condition for `train_last_final_at_utc`; the production CLI's documented basis (start time of the most recent completed prior game involving either team, a conservative lower bound of its final time) is the production semantics the frozen design adopts verbatim (§5). |
| 12 | Outcome / settlement | Scoring | **YES** | StatsAPI finals by `gamePk`. ML is binary (no push outcome exists for a completed official game). | Suspended games settle on the official final result whenever completed; a game never completed cannot settle and must be reported, not graded. |
| 13 | Series identity (CI blocks) | Scoring | **YES** | StatsAPI schedule series fields / the capture-time `series_id` label; ≥20 distinct series required. | None. |
| 14 | **Frozen model revision + the prediction itself** | Candidate leg | **NO for every historical population** | A compliant row carries `model_source_sha`, `as_of_utc`, `feature_max_available_at_utc` and a `candidate_p` produced by that frozen revision at that as-of instant. Forward capture stamps all four at run time. | No historical game has a pregame prediction record under one SHA (the frozen OddsPapi records lack `model_source_sha`, `as_of_utc`, and both feature/train timestamps, and carry study probabilities only). Generating predictions now, for games whose outcomes are known, under a revision chosen now is precisely the retrospective cure the evaluator's own docstring refuses ("cannot … cure a retrospectively chosen model"). |

**Audit conclusion:** the candidate leg fails historically on #4, #6, and #14 —
three *independent* blockers, any one of which is sufficient. The comparison legs
(#11, #12, #13) are reconstructible; the quote leg is assessed next.

## 3. Quote leg: does the SBR closing dataset satisfy #2077?

Dataset: `mlb_odds_dataset.json` (SBR-sourced; 13,121 games, 2021-04-01 → 2025-08-16;
six books; per-book `openingLine`/`currentLine`, each two-sided American; game
`startDate` at second precision; **odds entries carry no timestamps of any kind**).

| Contract clause (from `strict_paired_oos._validated`) | SBR evidence | Verdict |
|---|---|---|
| Same book both sides (`market_book == opposite_book`), same event + line + selection pair | Per-book entries bind both sides to one game (date + full team names + `startDate`); ML has no line ambiguity (`line="ML"` is a schema mapping, not evidence) | **PASS** (content) |
| Two-sided American prices, convertible to no-vig probabilities | `homeOdds`/`awayOdds` present for 96.5% of games (ML) across six named books | **PASS**, with a caveat: any quoted price of exactly −100 is invalid under the contract (`ODDS_INVALID`); such rows exist in ordinary book data and a single one, if submitted, blocks the whole evaluation |
| Both quotes before first pitch (`yes_at < kickoff`, `no_at < kickoff`) | No capture timestamps exist. `startDate` is the *game's* start, not a quote time | **FAIL — unprovable.** Stamping any time would be fabrication |
| Pair synchrony ≤ 120 s (`abs(yes_at − no_at) ≤ 120`) | No timestamps. `openingLine` vs `currentLine` are two *snapshots*, not two *sides*; the sides within `currentLine` have no synchrony evidence at all | **FAIL — unprovable** |
| Verified close: latest capture ≤ 1800 s before start (`MARKET_NOT_VERIFIED_CLOSE`) | "`Current`" is SBR's closing semantics with the **capture instant undocumented** — it cannot be shown to be within 30 minutes before first pitch, nor even before first pitch | **FAIL — unprovable** |
| Row PIT evidence fields (`as_of_utc`, `feature_max_available_at_utc`, `train_last_final_at_utc`, `model_source_sha`, `market_blind`, `candidate_p`, `existing_p`) | None exist in the dataset | **FAIL** (candidate/existing legs separately impossible per §2 #4/#6/#14) |

**Quote-leg verdict: NO.** The failure is not a format problem that mapping can fix —
the timestamps the contract exists to verify were never recorded. The dataset's
legitimate roles are the ones it already serves: beat-the-close **diagnostics**
(the Elo run) and a market reference series. It can never be the quote leg of a
strict paired run.

## 4. Evidence paths that remain

### Path 1 — Forward capture on the integrated stack (DraftKings quote leg) — **THE path**
Capture Lane A + Elo + a same-book DK pair live, in the T-30-minute window, under one
frozen SHA, using the built system (Phase 7 capture CLI + receipt-first wrapper +
strict evaluator on the integration/canonical stack). The Sep 2026 PIT
lineup/starter archive can corroborate pitcher availability for captured games but
is not a substitute for the capture record.
**Gating conditions, all external to the evidence design:** (a) Isaac lifts the
capture **activation HOLD**; (b) the integrated stack is merged with CI green;
(c) a freeze SHA is chosen at activation and the pricer/prepricing/Elo code is then
left untouched for the cohort's duration (any change splits the cohort — the
evaluator requires one SHA per evaluation).
**Realistic volume:**
- *2026 postseason remainder:* at most ~18 games across **at most 3 series** —
  fails both gates (300 games / 20 series) by an order of magnitude. Captures, if
  the HOLD lifted in time, are worth archiving but cannot produce a verdict and
  must not be pooled into the regular-season cohort.
- *2027 regular season* (opens late March; ~15 games/day league-wide), from
  activation, assuming disciplined capture in every game's window:
  every game captured → 300 games in ~3 weeks (mid-to-late April), series gate
  passed within the first week; ~5 games/day → 300 by roughly early June;
  ~2 games/day → 300 by roughly September. The binding constraint is capture
  operations in simultaneous T-30 windows, not data availability.

### Path 2 — Forward capture with a Kalshi quote leg (2027, same design as Path 1)
Identical candidate/existing legs captured live; the quote pair read from Kalshi
instead of a sportsbook page. **Additional gates:** Isaac's ruling A (exchange
bid/ask admissible under — or amending — the contract) and ruling B (a candle
accepted as the pair), plus the pair construction fixed in advance (§5, variant K).
This path removes the browser-capture bottleneck of Path 1; it changes nothing
about the candidate leg, which is why it is a *variant of forward capture*, not a
retrospective rescue.

### Path 3 — Kalshi historical candles, retrospective (Apr 2025 → ) — **CLOSED for promotion**
Quote side is the strongest historical quote evidence in existence (1-minute
candles with separate `yes_bid`/`yes_ask`, second-precision period timestamps;
8,062 settled game markets from 2025-04-16; volume would clear 300 games within
weeks of that date). It is **doubly gated and then blocked anyway**: rulings A and
B are pending, *and* the candidate leg fails §2 #4/#6/#14 for those games —
probable-pitcher availability and as-issued forecasts were not archived in
Apr 2025 → Oct 2026 (the PIT archive starts 2026-09-13 and covers 228 gamePks),
and no frozen pregame predictions exist. **Consequence: even with both rulings in
Lane A's favor, the admissible sample is zero games.** Maximum legitimate use:
market-leg diagnostics, exactly like the SBR Elo run.

### Path 4 — SBR retrospective — **CLOSED**
Fails §3 on every timing clause. Diagnostic use only (already realized for Elo).

### Path 5 — Frozen OddsPapi records (Aug 18–25, 2026) — **CLOSED**
The nearest miss on the quote leg (per-side `createdAt`; 67/68 games have a
timing-compliant pair from ≥1 book) — and still closed: candidate leg fails
§2 #4/#6/#14 (the records carry study probabilities and none of the PIT row
fields), the ceiling is n = 68 < 300 regardless, `createdAt`'s semantics as a
capture receipt are undocumented, and Isaac's prior disposition of the OddsPapi
market comparison (INCOMPLETE) stands.

### Path 6 — PIT lineup/starter archive alone (Sep–Oct 2026, 228 gamePks) — **CLOSED as a standalone**
Cures §2 #4 (and lineup availability) for its games only. No weather archive, no
frozen predictions, no contract-form quote pairs, and 228 < 300 even before the
other failures. Its value is as corroboration inside Path 1.

**Retrospective verdict: NONE.** Every retrospective design fails at least one
independent clause; pitcher availability (#4), weather-as-issued (#6), and the
frozen prediction record (#14) are the recurring killers, and none can be cured
after the fact without fabrication.

## 5. Predeclared design — ready to lock the moment a path opens

**`LANE_A_ML_PAIRED_DESIGN_V1`** (predeclared here; not locked, not authorized —
locking happens at activation, together with the freeze SHA):

- **Population:** MLB regular-season games, moneyline only (the Elo existing leg
  is ML-only; SPREAD/TOTAL stay out until a genuine comparison model exists).
  One row per game, selection convention **HOME** (`candidate_p` = Lane A
  P(home win); the complementary row would duplicate the same observation).
  Every capture *attempt* is logged; the campaign log — attempts, refusals,
  exclusions, with reasons — is part of the deliverable.
- **Legs, per row:** `candidate_p` from the frozen Lane A pricer run live at
  `as_of_utc` (Lane B, when present, stored labeled `MARKET_ANCHORED`, never the
  candidate); `existing_p` from the Elo floor walk-forward over completed games
  strictly before first pitch (training population R/F/D/L/W; `train_last_final`
  on the production CLI's documented basis); market probability = no-vig from
  the same-book pair. Outcome from StatsAPI finals.
- **Timing discipline:** pair from one book, skew ≤ 120 s, latest capture
  ≤ 1800 s before scheduled first pitch and before the model run; capture
  executed through the receipt-first wrapper so the archived record, its
  inputs, and its outcome journal are immutable and reconcilable.
- **Evaluator, unmodified:** `strict_paired_oos.evaluate()` at its defaults —
  `min_games = 300`, `min_series = 20`, series-block bootstrap 1,000 reps,
  seed 2074. Metrics: paired Brier and log loss, candidate vs existing **and**
  candidate vs market.
- **Pass rule (the evaluator's own):** `FORECAST_IMPROVEMENT_RESEARCH_ONLY`
  requires, for **both** baselines and **both** metrics, delta
  (candidate − baseline) < 0 **and** the 95% series-block CI entirely below 0.
  Anything else is `NO_DEMONSTRATED_FORECAST_IMPROVEMENT`. That label — a
  research-only forecast improvement over both the Elo floor and the market —
  is the ceiling this contract can award; it is not, by itself, a verified
  betting edge or a betting-authority promotion, which remain separate owner
  decisions.
- **Rejection semantics:** structural invalidity refuses at capture time and is
  logged (e.g. a −100 price cannot be archived — the capture layer mirrors the
  evaluator's odds rule). Captures that fail a gate at assembly are excluded
  *before submission* and reported individually in the readout with reasons;
  if any **submitted** row is rejected, the whole evaluation returns
  `BLOCKED_EVIDENCE` — no partial verdicts, no silent drops. Unsettleable
  games (never completed) are reported, never graded.
- **Freeze discipline:** one `model_source_sha` for the entire cohort; any
  change to the pricer, prepricing, or Elo code ends the cohort and starts a
  new count under the new SHA. Postseason captures form a separate cohort and
  are never pooled with the regular-season population.
- **Variant K (only if rulings A + B pass):** quote leg from Kalshi — for the
  selection team's winner market, the last 1-minute candle with
  `end_period_ts` < first pitch and first pitch − `end_period_ts` ≤ 1800 s;
  YES price = that candle's `yes_ask` close, NO price = 1 − `yes_bid` close
  (the complementary ask), both stamped at `end_period_ts` (pair skew 0 by
  construction); probabilities convert to American odds exactly; a candle
  yielding a price of exactly 0.50 on either side converts to −100 and is
  therefore unsubmittable — the game is excluded before submission and counted
  in the readout. All other design elements unchanged.

## 6. Decisions that remain — all Isaac's

1. **Lift the capture activation HOLD** (and when) — gates Paths 1–2.
2. **Kalshi ruling A:** exchange bid/ask admissible as the quote leg (or the
   contract amended to say so) — gates Path 2 / variant K.
3. **Kalshi ruling B:** a 1-minute candle's close accepted as the paired
   observation in place of an instantaneous capture — gates Path 2 / variant K.
4. **Freeze SHA selection at activation** — the exact revision the cohort runs
   under (the integrated/canonical head, or a successor, chosen then).

No Rocky-side construction remains before those decisions: the capture system,
the receipt-first safeguard, the evaluator, and this design already exist.
What does not exist — and cannot be built retroactively — is a historical
shortcut. Lane A's evidence starts accumulating the first day capture is
activated under a frozen SHA, and not before.
