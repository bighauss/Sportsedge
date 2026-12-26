# CP1: CBB player prop challenger. PAPER / 0u, experimental, unvalidated

Roadmap step 4. Owner ruling Dec 13 2026: CBB player props are priced (experimental section). This directory changes no frozen file (`research/freezes/code_identity_transitions_*.json` paths are
untouched; `models/cbb/` is untouched). The repo holds no DraftKings CBB prop history, so **no claim of
edge against DK is made or possible**. Design mirrors U1 (`research/nfl_usage_props/`).

## Files
- `capture.py`: pulls the documented CBBD `/games/players` endpoint (per-game team boxes with player
  lines) in 2-day windows, paced 1.5 s. Original bytes are stored unchanged with a `receipts.jsonl`
  line (url without key, sha256, bytes, team-box count, observed UTC). The key comes from
  `CBBD_API_KEY` and is never written. The capture directory is provider data: keep it out of git (0700).
- `cbb_props.py`: as-of loading (`load(dir, freeze_utc)` uses only files observed before the freeze
  whose bytes match their receipt; conflicting duplicate team boxes are dropped), walk-forward engine,
  NB distributions, joint double/triple-double simulation, owner exclusions. Stdlib only.
- `cp1_fit_eval.py`: fits on season 2025 (2024-25), evaluates 2026 (2025-26) and 2027 (2026-27 to date),
  writes `params.json` and `holdout_report.json` (aggregates only, no player rows or names).
- `cp1_cli.py`: CSV in (`player,team,market,line`, optional `opponent`; other columns, prices included,
  pass through unread), CSV out with `cp1_mean, p_over, p_under, p_push, proj_minutes, proj_pace` and a
  `status` per row (`PROJECTED`, `OWNER_EXCLUDED`, `NO_MODEL: ...`, `NO_PLAYER`, `AMBIGUOUS_PLAYER`,
  `NO_DATA: ...`, `BAD_LINE`). Output is written 0600.
- `test_cbb_props.py`: synthetic fixtures only.

```
python research/cbb_player_props/capture.py --season 2027 --start 2026-11-01 --end 2026-12-13 --out DIR
python research/cbb_player_props/cp1_fit_eval.py --data DIR --freeze-utc T --params-out P --report-out R
python research/cbb_player_props/cp1_cli.py --data DIR --cutoff-utc TIP_CUTOFF --freeze-utc T --lines in.csv --out out.csv
```

## Model
- Point in time: a projection uses only player-games on earlier slate days (tip UTC minus 10 h) or, in
  the CLI, tips strictly before `--cutoff-utc`, from files observed before the freeze.
- Minutes: EW (decay `lam_min`, fitted 0.80) of the player's own participated games, minutes
  normalised to 40 (overtime removed), shrunk by half a pseudo-game to 15. Participation-conditional:
  DNP rows (0 minutes) are not used and the holdout scores only players who played (DK voids DNPs).
- Pace: team EW `gamePace` x opponent EW pace / league pace (decay 0.90, 2 pseudo-games of league).
- Rates per pace-adjusted minute for points, rebounds, assists, 3PM, steals, blocks, turnovers: EW
  (decay `lam_rate`, fitted 0.95) shrunk with 40 pseudo-minutes to the 2025 league rate.
  Combos (PRA, P+R, P+A, R+A, S+B) are sums of means with their own fitted NB size.
- Season change multiplies every EW weight by 0.25 (fixed, not fitted); a projection needs >= 3 prior
  games in the current season. Opponent defensive adjustment: not used.
- NB size r fitted by MLE on 2025 per market (pts 3, reb 8, ast 6, 3PM 4, stl 6, blk 3, tov 16, PRA 4).
  Double-double / triple-double: 4,000-draw joint simulation, shared gamma minutes factor (shape 8.4,
  moment fit of actual/projected minutes on 2025), conditional NB sizes that keep each marginal r.
- Alt lines: any line, half or whole (whole lines report push).
- **NO_MODEL:** first-half player stats (CBBD player boxes are full-game only), first basket,
  FG made, FT made. Not used: injuries, lineups, closing lines, opponent defense.

## Holdout (2026 + 2027 to 2026-12-12: 7,337 games, 116,109 player-games; freeze 2026-12-13T03:12Z)
Eligible: played, >= 3 prior games this season, projected minutes >= 10. Full numbers in
`holdout_report.json` (pooled and by season; PIT deciles).

| market | mean pred / obs | 50% / 80% PIT coverage | proxy-line log loss CP1 / trailing-5 |
|---|---|---|---|
| points | 8.33 / 8.61 | .468 / .748 | .674 / .715 |
| rebounds | 3.49 / 3.57 | .481 / .783 | .651 / .708 |
| assists | 1.55 / 1.61 | .497 / .796 | .635 / .693 |
| 3PM | 0.875 / 0.906 | .507 / .805 | .548 / .591 |
| steals | 0.759 / 0.761 | .494 / .793 | .615 / .682 |
| blocks | 0.364 / 0.369 | .500 / .797 | .475 / .519 |
| turnovers | 1.22 / 1.24 | .495 / .796 | .632 / .699 |
| PRA | 13.37 / 13.79 | .494 / .782 | .677 / .716 |

Double-double (6,000 sampled rows): mean P .028 vs rate .035, log loss .124 vs .151 for the constant
pooled holdout rate (a baseline that sees the answer's average). Bins under-predict: .1 bin pred .139
obs .155; .2 bin pred .238 obs .286; .3 bin (n 25) pred .34 obs .52. Triple-double: too rare to judge.

Read honestly:
- Means run 2-4% low in every scoring market (3-4% for points and PRA; worse in 2027-to-date).
- Points (and P+R/P+A/PRA) PIT is not uniform: 14.6% of outcomes in the lowest decile and too few in
  deciles 2-4, so 80% coverage is .748. A single NB with r = 3 does not fit a bench player's low tail
  together with starters' spread. Count markets (reb, ast, stl, blk, tov, 3PM) are close to uniform.
- Double-double is under-predicted: the shared minutes factor does not capture all stat correlation.
- "Proxy line" = floor(trailing-5 mean) + 0.5 with a Laplace trailing-5 hit rate as the baseline. It is
  **not a book line** and says nothing about DK.
- **DK comparison: NO_DATA.**

## Frozen forward test plan (preregistered 2026-12-13, before any capture is scored)
- **Population:** every DK two-sided CBB player prop row (same capture, last quote strictly before tip,
  both sides present, duplicates out) for markets CP1 models, owner exclusions removed; CP1 frozen at
  `params.json` as committed; history cutoff = tip, freeze = capture time.
- **Primary metric:** per row, binary log loss of CP1 P(over) (push excluded, renormalised) minus DK
  two-way no-vig P(over). Mean difference, 95% bootstrap CI resampled by game (10,000 draws, seed
  20261213). k = 1 primary comparison.
- **Grading:** CBBD `/games/players` confirmed by a second public box score; DNP = VOID. No grader
  exists yet (`NO_GRADER`); nothing is reported before it exists. No DK CBB prop capture route exists
  in the repo either (`NO_PRICE`).
- **Stopping rule:** one read at >= 500 graded rows from >= 5 slate days and >= 40 games; no peeking.
- **Verdict:** CI wholly below 0 = SUPPORTED (a proposal only; owner word and RISK_POLICY gates A-E
  required); wholly above 0 = KILLED; else INCONCLUSIVE.
- PAPER / 0u throughout. No CLV.

## Private canonical-card sidecar (no enrollment)

`python -m research.cbb_player_props.cp1_card_sidecar --card cbb_card.json --offers private-offers.json --receipt private-offers-receipt.json --history PRIVATE_CAPTURE_DIR --out private-cp1.json`

This consumes the unchanged canonical CBB card and writes a separate, 0600 research report.
The private offer array is an operator-normalized handoff, **not** a sportsbook connector or
source-authentication service. Independently verify and retain the original capture, one-to-one
DK/CBBD event and player identities, current-team evidence, and availability before asserting
these fields. The receipt supplies `source: DraftKings`, `sha256` of the exact array bytes and
`observed_utc`. Each offer defines `game_id`, `team_id`, `opponent_id`, `team`, `opponent`,
`cbbd_player_id`, `dk_event_id`, `dk_player_id`, `tipoff_utc`, `captured_utc`, `availability`,
`availability_observed_utc`, exact `market`, `period`, `offer_type`, `line`, and paired
`side_a`/`price_a`, `side_b`/`price_b`. UTC Z timestamps only. A main FG offer uses
OVER/UNDER (YES/NO for binary offers); binary has no numeric line. A hash over this handoff
does not authenticate its upstream claims, and `CONFIRMED` is an operator attestation.

The adapter matches fixture orientation and tip to the canonical card, requires admissible
pre-freeze clocks and CP1 current-season team history, excludes same-slate-day history,
retains every attempted row by status, and leaves alternates parlay-only and first-half
props unpriced. It reuses CP1's committed parameters and distribution functions. Outputs
probabilities (side A/B plus push), not displayed odds, rankings or EV. No official picks,
H1 or CP1 forward-test rows, or private board data are published. Missing capture is NO_PRICE;
do not manufacture timestamps, roster evidence, or prices to get a row through.
