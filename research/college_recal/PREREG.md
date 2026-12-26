# Preregistration: college score-level recalibration (CBB and CFB). PAPER / 0u

**Status:** written and committed **before** the CBB hold-out below is scored. The registration
time is the commit time of this file. The hold-out is scored once, by
`cbb_recal.py score`, and only after this commit. Nothing here changes the frozen CBB or CFB
model, P1, CAL-R1, C431-A, any card, ledger or model weight (CBB and CFB card model weight stays 0).
No edge is claimed by any outcome of this test.

## Relation to existing registrations (not duplicated)

| Existing | What it tests | Here |
|---|---|---|
| CBB-P1 (`research/cbb_pace_p1`) | pace rescale, forward from 2026-12-21 | untouched; no row here is in its window |
| CBB-H1 (`research/cbb_hca_h1`) | out-of-sample HCA, season-2026 screen, KILLED | its frozen-method replica is reused as this baseline |
| CBB E1 / H2 / ML-1 (`docs/research/CBB_STATISTICAL_CHALLENGERS_PREREG_20261224.md`) | season-2026 hold-out from Jan 15 | untouched; this test uses season 2027 only |
| CAL-R1 (`research/cbb_calibration`) | probability shrink K=0.5 on the live card, forward | untouched; MKT below is a score-level, fitted, retrospective analogue and never counts toward CAL-R1 |
| C431-A (`research/cfb_bias/PREREG_CFB_TOTALS_FIX.md`) | CFB totals bias fix, forward n=300 | **governs CFB totals.** Followed exactly: not rescored here (see CFB) |

## CBB

### Data (private, never committed; hashes only)
- Box scores: CBBD `games/teams`, season 2027, `cbb_d1/cbbd_games_teams.raw.json`, sha256
  `405a51a9c1ce2e55a1065ea06393efdc708bcd472320e633521cef783440e6e5` (tips 2026-11-01 to 2026-12-19 UTC).
- Lines: CBBD `lines`, season 2027, provider "Draft Kings" (`spread`, `overUnder`, both moneylines),
  `bench/cbb_lines_s2027.json`, sha256 `dea7c9d661fe9da3c97daa546f88492d2d1afe2986098994405fe0047414762a`.
  The capture has **no DK spread or total prices** (`NO_PRICE`), so spread/total log loss vs no-vig is not
  computable; moneyline log loss uses both DK moneylines.
- No CBBD or CFBD call was made for this work.
- Row file `cbb_rows_LOCAL.json` (contains DK lines; scratchpad only), sha256
  `96c3a25008ba7cb309ded86bcd6eacad39b5d0ef834fe2138be7d4398f6a57cc`.

### Baseline (a replica, not CBBD ratings)
The frozen model cannot be backtested (audit D6: CBBD adjusted ratings are a current snapshot).
Baseline = the frozen-method replica of `research/cbb_hca_h1/screen.py` arm "base": venue-blind
ridge ratings (λ = 3) refit every 4 days from 2026-11-12 on finals with `day < freeze`, frozen pace
form, HCA = in-sample mean residual of prior non-neutral finals (≥ 50), teams need ≥ 3 prior finals.
Disclosure: a first diagnosis pass used the P1-screen ridge-with-HCA-column arm. Its HCA averaged
16.9 points on the fit split, unlike the frozen model's own method, so it was replaced by this
baseline before anything was fit. Only fit-split rows were read in either pass.

### Split (fixed by date, not by result)
- Fit: projected games with `day < 2026-12-06` (2026-11-12 to 2026-12-05): 1,016 games, 998 with DK lines.
- Hold-out: `day >= 2026-12-06` to the end of the capture (2026-12-19 UTC): 455 games, 441 with DK lines,
  396 also with both DK moneylines. It is the last graded period on disk, and no row of it was used
  for fitting or diagnosis.

### Candidates (fitted on the fit split only; frozen in `cbb_params.json`)
params sha256: `bb7e1ab762f9c7a9fe827c1696d3ad2497837dd6b86135a3971ef7c9f66c1911`

- **LIN**: linear intercept/slope recalibration.
  `total' = 59.579 + 0.59696 × proj_total`; `margin' = 1.02260 × proj_margin − 5.3088 × [non-neutral]`.
  Margin SD for ML 13.694.
- **MKT**: shrink toward the DK line, `x' = w x + (1 − w) DK`, w by least squares through the origin
  of (actual − DK) on (model − DK), clipped to [0, 1]: `w_total = 0.12043`, `w_margin = 0.00522`.
  Margin SD for ML 11.802. Uses the captured (closing-side) DK line.

Code: `research/college_recal/cbb_recal.py`, sha256
`9ca6b15c95a9f0462236f9c9ceb49ff50223b77727cd743b7f0844f63894f765` at registration.

### Metrics and rule (scored once)
- Rows: hold-out games with a DK spread and total (same rows for every arm).
- **Primary (4 tests: LIN/MKT × total/margin):** paired per-game difference
  `|actual − baseline| − |actual − candidate|` (positive = candidate better). Margin uses all games
  (neutral included). Date-clustered percentile bootstrap, 10,000 resamples, seed 20261226;
  two-sided bootstrap p. **Holm** across the 4 tests, α = 0.05.
- **PASS** iff Holm-adjusted p < 0.05, the date-clustered 95% CI lies entirely above 0, **and** the
  game-clustered 95% CI (sensitivity for the hold-out's ~14 date clusters) also lies above 0.
  Otherwise FAIL. A PASS means "repairs the replica's score error", nothing more.
- **Secondary (no promotion, no Holm):** candidate vs DK MAE (`|e_dk| − |e_cand|`, same bootstrap);
  moneyline log loss of `Φ(margin/SD)` (baseline SD 12.5 frozen, candidates their fit SDs) vs the DK
  multiplicative no-vig probability, paired differences with the same bootstrap.
- **Edge statement:** only a candidate whose secondary CI vs DK lies entirely in its favour would
  even be eligible for a *new* forward registration. Nothing ships from this test; PAPER / 0u.

### Diagnosis already seen (fit split only; `cbb_diagnosis_fit.json`)
Totals: actual on model slope 0.597 [0.501, 0.694]; projected-total SD 13.4 vs DK 9.5; encompassing
OLS weights model 0.13 / DK 0.79; total MAE 14.19 vs DK 12.95 on DK games; pace terciles bias
fast −4.9, slow +3.3; possessions bias −1.40. Margins: HCA applied 11.1 (13.6 → 10.0 over the
freezes) and home-margin bias −4.96; slope 1.08 [0.97, 1.18]; encompassing weights model 0.05 /
DK 0.97; margin MAE 12.08 vs DK 9.59 (non-neutral DK games). Days since freeze (0–3) show no trend.

## CFB: NO_DATA for a retrospective hold-out; C431-A governs totals

- The frozen CFB model needs point-in-time CFBD `/stats/season/advanced` (endWeek = W − 1) for every
  week. None is on disk (only a 2026-12-19 end-of-season snapshot, which leaks into every regular-season
  week), and no CFBD call is allowed (shared free pool ≈ 21 calls, below the owner's floor). Without
  point-in-time projections there is no fit period and no honest hold-out: **NO_DATA**.
- Missing, exactly: CFBD `/stats/season/advanced?year=Y&excludeGarbageTime=true&startWeek=1&endWeek=W-1`
  for each scored week W (≈ 11 calls for 2026 weeks 4–14, more per extra season), or archived frozen-model
  projections per game with their capture times.
- CFB totals: the 2026-12-24 owner-approved paper replacement is C431-A, already registered on
  2026-12-12 as a forward test (n = 300, harm-only interim after the 2026 postseason). It is followed
  exactly and not re-scored, re-sliced or refit here.
