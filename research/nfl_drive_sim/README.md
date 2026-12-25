# D2: NFL drive-by-drive game simulation challenger. PAPER / 0u

D2 is a research challenger. It is not a betting model, it has no validated card weight, and it makes
**no DraftKings edge claim**: we hold no DK price history to test one. Every result below is a
calibration result against actual games, not a profitability result.

## What it does
- `drive_sim.py`
  - `parse_pbp`: turns nflverse play-by-play (REG only) into ordered drive records: outcome
    (TD, FG attempt, punt, turnover, downs, end of half, safety, opponent TD), points scored by each
    side from score changes, pass/rush yards (pbp `yards_gained` by play type, so sacks count against
    passing), first downs, FG distance/result, punt flag, and clock time to the next drive.
  - `Engine`: walk-forward. It learns only from games added before the target date (`walk` in
    `d2_fit_eval.py` adds a date's games only after all of that date's games are predicted).
    - Team offense and defense drive-outcome rates, season-decayed and shrunk to league (`shrink_m`).
    - Multiplicative home-field factor per outcome; none at neutral sites (from `schedules`).
    - Game state: `normal`, `lead` / `trail` (second half, margin of 9+) and `eoh` (drive starts with
      120 s or less left in the half). These shift the outcome mix and the clock-time pool (pace).
    - FG make probability by 5-yard distance bin, from cumulative league kicks.
    - Yards, first downs and FG distance come from resampled recent drives with the same outcome:
      the team's own drives with weight n/(n+`pool_k`), otherwise the league's.
  - `simulate`: a seeded Monte Carlo of each game (`game_seed` = sha256 of seed and game_id).
    - Output: quarter-by-quarter scores plus OT, and per-team pass/rush/total yards, first downs,
      turnovers, FGs made/attempted/longest and punts.
    - Also the scoring path (for race-to-X) and the first scoring team and method.
    - Regular-season OT: 10 minutes, ties allowed. 2019-2024 use modified sudden death; 2025 on, both
      teams possess.
  - `price(sims, market, ...)`: returns model probabilities for a supplied line. Push probability is
    reported separately.
    - Covered: spread, moneyline, three-way, total and team total for FG/REG/1H/2H/Q1-Q4; winning
      margin; highest-scoring half and quarter; overtime; race to X; first scoring team and method.
    - Full game only: team (pass/rush) yards, turnovers, FGs made, longest FG, punts and first downs.
    - Anything else returns `NO_MODEL` with a reason. `REGISTRY_MAP` lists every NFL `game` and
      `period` family from `sportsedge/registry/market_registry.csv`; the registry file itself is unchanged.
    - 2H includes OT by default (`ot_in_2h`). Check each book's settlement rule.
- Every table is read through `research/nfl_warehouse/warehouse.as_of`, which rejects a tampered capture.

## Fit and holdout
    python research/nfl_drive_sim/d2_fit_eval.py --wh WAREHOUSE_DIR --freeze-utc 2026-12-13T03:00:00Z \
        --params-out research/nfl_drive_sim/params.json \
        --report-out research/nfl_drive_sim/holdout_report.json --sims 2000 --seed 20261213

**Tuning:** `shrink_m` and `season_decay` were grid-tuned on drive-outcome log loss for walk-forward
2020-2024 drives only. Everything else is fixed. Chosen values: `shrink_m`=200, `season_decay`=0.5.

**Holdout:** 466 games, 2025 REG plus 2026 REG with game_date before 2026-12-13. Scores from pbp
matched the schedule finals in all 466 games. Details are in `holdout_report.json` (aggregates only).

| check | D2 | baseline / actual |
|---|---|---|
| Full-game margin log score (lower is better) | 3.912 | 3.945 (empirical 2019-24 pmf); diff -0.032, 95% CI [-0.078, +0.008] |
| Full-game total log score | 4.046 | 4.069; diff -0.024, CI [-0.057, +0.012] |
| Home-win log loss (ties count half) | 0.655 | 0.691; diff CI [-0.052, -0.020] |
| Margin coverage, 50/80/90% | 0.59 / 0.81 / 0.92 | nominal |
| Total coverage, 50/80/90% | 0.46 / 0.78 / 0.88 | nominal |
| Mean total points | 47.3 | 46.0 actual (sim about +1.3 high) |
| Quarter shares Q1-Q4 | .202 / .287 / .213 / .297 | .198 / .304 / .210 / .289 |
| 2H mean points | 24.2 | 23.1 |
| Highest-scoring half (1H / 2H / tie) | .447 / .520 / .034 | .455 / .500 / .045 |
| OT rate | 3.5% | 5.8% |
| Team total yards | 344 | 330 (sim +15 high) |
| Team FGs made / longest made | 1.74 / 36.5 | 1.75 / 37.3 |

**Honest reading:**
- Margin and total log scores beat an uninformed baseline only by amounts whose CIs include zero.
- Home-win log loss is clearly better than the base rate, but that only says team strength carries
  signal. It says nothing about the market.
- Known biases:
  - The sim is a little high on scoring and yards. It runs about 0.8 more drives per game than real
    games: the clock-time pool is shorter than 2025-26 drives, even after the `recent_window` restriction.
  - Q2 is under-shared and Q4 over-shared.
  - OT happens too rarely: the score distribution has too little mass on exact ties.
  - The 50% total interval under-covers (46%).
- None of these were tuned away on the holdout.

## Preregistered forward test (not yet run; no DK history exists)
- **Model:** frozen at this commit's `params.json`, seed 20261213, 2000 sims per game. Training uses
  only games strictly before the game date, through `as_of` with a freeze time before kickoff.
- **Markets:** FG, 1H and Q1-Q4 spread, total and moneyline/three-way; team totals; OT yes/no.
  Only quotes where DraftKings shows **both sides** captured before kickoff, with original bytes and UTC
  observation time kept per `RISK_POLICY.md`.
- **Metric:** mean log loss of D2 versus the DK no-vig probability (two-sided multiplicative
  normalization), on the same quotes. Pushes are excluded from the binary outcome.
- **Inference:** a game-clustered bootstrap (resample games, 10,000 draws, seed 20261213) of the mean
  log-loss difference, by market family and pooled.
- **Stopping:** evaluate at 150 graded games, or the end of the 2027 regular season, whichever comes
  first. No interim peeking for promotion.
  - The challenger fails if the pooled 95% CI upper bound is at or above 0.
  - A pass is still only research evidence. Promotion requires gates A-E in `RISK_POLICY.md` / Issue #10.
- **Status: PAPER / 0u.** No stake, no card, no risk-cap change.

## Not covered (NO_MODEL)
Exact score, odd/even, reach-X, halftime/full-time, both halves, period scoring specials and all
player props. Period-level yards, turnovers and FGs are also not covered.

## Tests
    python -m pytest -q research/nfl_drive_sim
These are synthetic fixtures only: no real data, no prices.

## Board pricer (`d2_board.py`)

Prices DK game/period/team rows (spread, moneyline, total, team_total; FG/REG/1H/2H/Q1-Q4) from a
board CSV: `home,away,market,period,side,line,price_a,price_b`. The engine is fit on warehouse games
final before `--freeze-utc`. Output is private JSON labelled `PAPER_0U_D2_EXPERIMENTAL`, for the
experimental section only. Neutral sites are not flagged (regular season). Other markets → NO_MODEL.

Special-market board rows also carry `selection` and optional `params` (`k=v;k=v`). Use explicit
`side=home|away` for winning margin, three-way and both-halves markets; team-stat rows require
`side=home|away|game`, `selection=over|under`, and `period=FG`. Full-game-only specials do not
price other periods. The only recognized parameter sets are winning margin `lo;hi`, race-to
`points`, reach-X `points;mode` (either/both), exact score `home;away`, and both halves `mode`
(win/cover; cover also requires `h1_line;h2_line`). Multiway selection rows must leave `price_b`
blank: another runner is not necessarily the complement. Existing one-sided heuristic reference
is not a verified no-vig market probability. These are input identity checks, not release gates.

## Recalibration, Dec 13 2026 (`recal_train.py`, `recal_holdout.py`)

The owner's Week 14 test showed totals running high (mean P(over) .59) and favourites being faded. Two parameters
were fit on **train seasons 2021-2024 only**; no DK line was used:
- `shrink_m` 200 → 70, chosen so the margin calibration slope is about 1.
- new `clock_scale` 1.065, which scales drive elapsed time so the mean total bias is about 0.

Holdout 2025-26 (464 games): win log loss .6548 → .6452, margin slope 1.42 → 1.13, MAE 10.31 → 10.19.
Total bias went from +1.39 to −1.37. QB and injury information is still not modelled. The experimental card
withholds rows whose model and DK probabilities differ by more than 0.12 (RISK_POLICY.md; it was 0.15 until Dec 21 2026).

### Consensus audit correction (research only)

`edge_audit.py` now reads the same hash-verified schedule capture as the
walk-forward game loader at the requested archive freeze, not the newest
schedule file. Spread and total use D2's actual market probability function.
For the binary no-vig comparison, model probabilities are conditional on
non-push outcomes; realised pushes are excluded and all-push simulations are
counted rather than scored. ROI buckets are per decisive outcome only.
The report additionally includes paired Brier/log-loss differences, weighting
each game equally and bootstrapping games (rather than complementary sides),
with descriptive intervals suppressed below 30 games. The schedule consensus
is still **not DraftKings or historical point-in-time odds**; a recent archive
can contain revised prior-season records. The checked-in original
`edge_audit_report.json` is unchanged and predates these corrections. Rerun to
a new output path with a retained verification-ready archive. No model
parameters, live pricing, admission, or betting approval are changed.
