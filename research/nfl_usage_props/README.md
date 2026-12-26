# U1: NFL player usage + prop projection challenger. PAPER / 0u, not on any card

Roadmap step 1 (`docs/ROADMAP_20261213.md`). A research challenger only: it prices nothing for a card,
does not edit the frozen runner (`models/nfl/runit_ledger.py`), the P2S-1 window
(`research/nfl_props_two_sided/`) or the frozen workload challenger (`research/nfl_challengers/exp1_workload/`).
No claim of edge against DraftKings is made or possible here: the repo holds no DK prop history.

## Files
- `usage_props.py`: data parsing (every table read through `warehouse.as_of(dir, table, t)`), the
  walk-forward usage engine, count/yard distributions, P(over) per market. Stdlib only.
- `fit_eval.py`: fits on 2019-2024 REG weeks, evaluates the holdout, writes `params.json` and
  `holdout_report.json` (aggregate numbers only).
- `cli.py`: one week's projections. CSV in (P2S-1 capture columns: `player,team,game,market,line,
  over_price,under_price,capture_time_ct,book`; only `player,team,market,line` are needed, prices are
  never enter the projection and pass through; the documented capture aliases `over_price` and
  `under_price` are copied to renderer fields `price_over` and `price_under` when missing), CSV out with `u1_mean, p_over, p_under, p_push`, usage features and a
  `status` per row (`PROJECTED`, `NO_MODEL: ...`, `NO_PLAYER`, `AMBIGUOUS_PLAYER`, `BAD_LINE`, `PRICE_ALIAS_CONFLICT`, `BOOK_NOT_DK`). Conflicting nonblank
  quote aliases or explicitly non-DK quoted rows are held; missing book labels are not authenticated.
  Without `--lines` it writes means, P(anytime TD) and P(2+ TD) for every skill player of the week's teams.
  An output that carries DK prices must stay private (written 0600).
- `test_usage_props.py`: synthetic fixtures only.

```
python research/nfl_usage_props/fit_eval.py --wh WH --freeze-utc 2026-12-13T03:00:00Z --params-out P --report-out R
python research/nfl_usage_props/cli.py --wh WH --season 2026 --week 15 --freeze-utc T --lines in.csv --out out.csv
```

## Model
- Per player-week, only player-games with `(season, week)` strictly before the target. Exponentially
  weighted (per own game) shares: target share, carry share, pass-attempt share (QB), red-zone (inside
  the 20, from pbp) carry and target shares; snap share is computed and output but not used in a mean.
  Team volume (pass attempts, carries, red-zone carries/targets; plays = att + carries) is the team's EW
  history shrunk by one pseudo-game to the training league mean. Per-opportunity rates (catch rate,
  yds/target, yds/carry, comp%, yds/att, TD%, INT%) are shrunk to 2019-2024 league priors with fixed
  pseudo-counts (30 targets, 40 carries, 100 attempts).
- Fitted on 2019-2024: player decay 0.70 and team decay 0.90 (grid, Poisson deviance of targets,
  carries, attempts); rush/rec TD means `b_rz x RZ opportunities + b x opportunities` (Poisson MLE);
  NB size r per count market (r = 1e6 means Poisson; pass TDs came out Poisson); yards = atom at <= 0 with
  logistic(ln mean) mass plus a gamma on the positive part, shape fitted by MLE, mean-matched.
- Markets: pass yds/TDs/attempts/completions/INTs, rush yds/attempts/TDs, rec yds/receptions/TDs,
  rush+rec yds, pass+rush yds (fitted as their own yard markets on the summed mean), anytime TD
  (NB on rush TD + rec TD means; pass TDs excluded), 2+ TDs, any alternate rung.
- **NO_MODEL:** longest rush, longest reception (per-play pbp would allow it; not built in U1).
- Not used: injuries, depth charts, closing lines, weather, opponent defense. Conditioning: the
  holdout scores players who recorded a stat line that week (DK voids non-players); eligibility is set
  from pre-game projections only (pass >= 15 att, rush >= 3 carries, rec >= 2 targets, TD >= 0.05).

### Point-in-time caveat (stated, not repaired)
The warehouse capture was observed 2026-12-13 for all seasons, so `as_of` cannot reproduce what the
nflverse file looked like before each historical week. Hindsight is excluded by the row filter
(strictly earlier weeks) only; later stat corrections inside earlier weeks may leak. Priors and the
2019 early weeks use 2019-2024 league means (training-period only).

## Holdout (2025 REG + 2026 REG games before 2026-12-13: 466 games, 31,291 projected player-games)
Full numbers: `holdout_report.json`. Pooled, selected:

| market | n | mean pred / obs | 50% / 80% PIT coverage | proxy-line log loss U1 / trailing-8 |
|---|---|---|---|---|
| receptions | 5344 | 3.19 / 3.01 | .521 / .817 | .663 / .678 |
| rec yds | 5344 | 35.7 / 34.2 | .520 / .814 | .665 / .688 |
| rush att | 2417 | 9.09 / 8.88 | .527 / .795 | .658 / .682 |
| rush yds | 2417 | 39.8 / 38.5 | .542 / .826 | .660 / .678 |
| rush+rec yds | 4582 | 54.5 / 52.1 | .549 / .838 | .666 / .681 |
| pass yds | 972 | 213.9 / 206.1 | .629 / .871 | .684 / .709 |
| pass att | 972 | 30.1 / 28.9 | .684 / .870 | .659 / .695 |
| pass TDs | 972 | 1.38 / 1.36 | .495 / .793 | .655 / .770 |

Anytime TD (n 8590): mean P .249 vs rate .252, log loss .471; reliability bins are within ~2 points
except the .4 bin (pred .449, obs .375, n 496). Read honestly:
- Means run 2-5% high in most markets (pass yds +3.8%).
- QB volume/yards distributions are too wide (PIT piled in the middle, 80% coverage .87): dispersion
  fitted on 2019-2024 does not transfer cleanly. Receiving/rushing PITs are close to uniform.
- "Proxy line" = floor(trailing-8 mean) + 0.5, a model-free pre-game line, **not a book line**. It
  shows U1 beats a naive mean, nothing about DK. The trailing-8 TD baseline is weak (zero means).
- **P2S-1 overlap: NO_DATA.** P2S-1 and the frozen `prop_row` are anchored on DK prices; no DK
  two-sided capture for 2025-2026 is in the repo or warehouse, so there is no shared row to score.

## Frozen forward test plan (preregistered 2026-12-13, before any capture is scored)
- **Population:** every DK two-sided NFL player prop row accepted by the P2S-1 intake rules (same
  capture file, last capture strictly before kickoff, quote sanity, duplicates out, `book == DK`), for
  markets U1 models; U1 frozen at `params.json` as committed, freeze time = that capture time.
- **Primary metric:** per row, binary log loss of P(over) vs outcome: U1 `p_over` (renormalised to
  exclude push) minus DK two-way no-vig P(over). Mean difference, 95% bootstrap CI resampled **by game**
  (10,000 draws, seed 20261213). k = 1 primary comparison; no other metric can rescue it.
- **Grading:** nflverse player stats confirmed by a second public box score (the P2S-1 two-source rule);
  DNP = VOID. Grader is the P2S-1 `NO_GRADER` gap; nothing is reported before it exists.
- **Stopping rule:** one read at >= 300 graded rows from >= 2 NFL weeks and >= 20 games; no peeking.
  If the 2026 season ends first, the read waits for 2027 week 1 onward under the same frozen params.
- **Verdict:** CI wholly below 0 = SUPPORTED (a proposal only; promotion is the owner's word and
  RISK_POLICY gates A-E); wholly above 0 = KILLED; otherwise INCONCLUSIVE. Recorded either way.
- PAPER / 0u throughout. DK is the only benchmark. No CLV.

## Research pricing correction: integer yard lines

Positive yards are bucketed to the nearest positive integer (a positive draw below 1.5 yards becomes 1). For a positive integer line `n`, the push mass is `F(n)-F(n-1)`; the adjacent half-lines share that same discrete CDF. A one-sided `n+` rung includes the push mass. The fitted atom represents all nonpositive yards, not an identified zero-versus-negative split: at lines at or below zero this pricer returns `NO_MODEL: SIGNED_YARD_TAIL`, until a signed tail is fitted using pregame-available training data. Nonfinite lines are rejected. The checked-in parameter/holdout artifacts are the pre-correction continuous distribution; the discretization is a structural research change, not a recalibration or a claim of improved holdout accuracy. It requires a fresh point-in-time rerun before any model promotion. PAPER / 0u.

## U1-TD challenger: player TD skill (2026-12-14). PAPER / 0u, not the frozen U1
- **Defect found on the BUF@GB run (2026-12-13):** U1 prices rush/rec TDs with one league-wide rate per
  (red-zone) touch, so player finishing skill is invisible. Holdout 2025-26 anytime TD: Josh Allen
  predicted 0.246 vs observed 0.536 over 28 games; RBs as a group over-predicted (0.303 vs 0.270).
- **Term:** `rtd *= (EW observed rush TDs + k_r) / (EW usage-implied rush TDs + k_r)`, same for `ctd`
  with `k_c`; EW weights = `lam_player`, prior weeks only. Off unless params carry `td_skill`.
- **Fit / evidence:** `td_skill_eval.py` -> `td_skill_report.json`. k_r = 3, k_c = 5 picked on 2019-2024
  REG only; holdout 2025-26 REG anytime-TD log loss 0.47120 -> 0.46917, better for QB, RB, WR and TE;
  game-clustered paired gain 17.8 (95% CI 6.4 to 29.6, 475 games). Not a DK edge claim.
- **Params:** `params_td_skill_20261214.json` = frozen `params.json` + `td_skill`. `params.json` is
  unchanged, so the preregistered forward test above still scores frozen U1. Run the challenger in
  shadow with `cli.py --params research/nfl_usage_props/params_td_skill_20261214.json`. Promotion to
  frozen U1 needs its own forward test and the owner's word. A `fit_eval.py` refit does not fit `td_skill`.

### Evidence bound (2026-12-16). Not a rerun, not a card
The paired holdout in `td_skill_report.json` is unbound. This repo has
`research/nfl_warehouse/warehouse.py` and does not have `receipts.jsonl` or the table bytes.
`td_skill_eval.py` requires `--wh`. `load_warehouse` on an empty directory fails closed with
`NO_DATA: stats_player_week_2019 has no capture before 2026-12-14T01:03:43Z` at freeze
`2026-12-14T01:03:43Z`. Those holdout numbers were not regenerated and are not claimed as reproduced.
The bound artifact is the synthetic pricing-mean sha256
`66edcc48a11293afeeb419e20ec667e64704c202735c0b34b732064687f7d5ee` pinned in
`tests/test_u1_td_773_synthetic_parity.py` (8-week league matching `test_td_skill_off_by_default`,
params with no `td_skill`, canonical mean dicts identical at `4dc5ff47^` and HEAD). `{k_r: 3, k_c: 5}`
on the HEAD copy moves at least one mean; that difference is not a holdout result. PAPER / 0u.
