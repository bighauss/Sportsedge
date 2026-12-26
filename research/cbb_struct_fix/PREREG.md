# Preregistration: CBB-S1 structural fix (pace, home court, efficiency shrinkage). PAPER / 0u

**Status:** written and committed **before** the hold-out below is scored. The registration time
is the commit time of this file. The hold-out is scored once, by `cbb_s1.py score`, and only
after this commit. Nothing here changes the frozen CBB model, P1, H1, CAL-R1, the rating-stretch
test, any card, ledger or weight. CBB card model weight stays 0. No edge is claimed by any outcome.

## Why (diagnosis already published in `research/college_recal/RESULTS.md`, fit split only)
The frozen-method replica's totals are over-dispersed (slope 0.597, fast-pace third −4.9, slow
+3.3, possessions bias −1.40) and its home edge is inflated (home-margin bias −4.96). The
recalibration test repaired the scores from outside (LIN failed, MKT passed only by becoming DK).
S1 repairs the three causes inside the projection and uses **no market input**.

## Candidate S1 (`cbb_s1.py`, structural, no DK input)
Per 4-day freeze, on finals with `day < freeze` only (same freezes, games and eligibility as the
baseline rows of `research/college_recal`):
1. **Possessions:** opponent-adjusted additive ridge `poss = mu + p_home + p_away` (λ_p), projected as
   `L_p + p_home + p_away`, where `L_p` = mean possessions of finals in the last R days before the
   freeze (≥ 30 games, else season to date). Replaces the multiplicative product of raw means.
2. **Home court:** a ±0.5 per-100 HCA column inside the efficiency ridge, ridge-shrunk (λ_h) toward
   the prior `h0 = 5.094` per 100 (≈ 3.5 points at average pace). `h0` is the mean full-season ridge
   HCA of four **completed** Torvik seasons 2022–2025 (`cbb_s1_hca_prior.json`, source hashes
   inside; all ended before season 2027, so it is point in time). λ_h = ∞ means HCA fixed at `h0`.
3. **Efficiency:** team offence/defence ridge λ_e toward the league mean; league level `L_e` from the
   same last-R-days finals.

### Spec selection (fit split only: rows with `day < 2026-12-06`, n = 1,016)
Grid: λ_e ∈ {1, 3, 10, 30, 100}, λ_p ∈ {1, 3, 10, 30, 100}, R ∈ {7, 14, season}, λ_h ∈ {50, 200,
1000, ∞}; 300 specs. Rule: minimum of fit-split total MAE + margin MAE (ties by key order).
Disclosure: the first grid had λ_e, λ_p ∈ {3, 10, 30, 100}. Both optima sat on its lower edge, so
the value 1 was added and the grid rerun. Both passes read fit-split rows only. λ_p = 1 is still on
the edge of the revised grid; it was not extended again.

**Selected:** λ_e = 3, λ_p = 1, R = 14, λ_h = ∞ (HCA fixed at the prior). Margin SD for ML 14.000.
params sha256: `1355991c740cdc027be59ddf0314ce72c03e47ccd7b5d4b2b0d4d1e524743d72`

Fit-split reads (all 1,016 rows):

| | baseline | S1 |
|---|---:|---:|
| total MAE | 14.286 | 13.717 |
| margin MAE | 11.644 | 11.133 |
| possessions bias (actual − proj) | −1.40 | +0.28 |
| home-margin bias | −4.96 | +3.24 |
| total slope (actual on proj) | 0.597 | 0.758 |

The fit split prefers HCA fixed at the prior over an estimated one: the best finite λ_h (1000)
cuts the home-margin bias to +0.51 but has margin MAE 11.240. That arm, **S1h** (λ_h = 1000, same
other settings, margin SD 14.240), is reported on the hold-out as a secondary read only.

Code sha256 at registration: `cbb_s1.py` `3e9833745898db5002da7452c287b22d7215b3141678ad3308a32a31da689ee1`;
grid scores `cbb_s1_grid_fit.json` `c8adad48a559d23db9178eb64c9e2e4b4c85596979585054f95b99f72989d15b`.

## Data (private, never committed; same files and hashes as `research/college_recal/PREREG.md`)
- Boxes: CBBD `games/teams` season 2027, sha256 `405a51a9c1ce2e55a1065ea06393efdc708bcd472320e633521cef783440e6e5`.
- Lines: CBBD `lines` season 2027 (DK), sha256 `dea7c9d661fe9da3c97daa546f88492d2d1afe2986098994405fe0047414762a`.
- Baseline rows `cbb_rows_LOCAL.json`, sha256 `96c3a25008ba7cb309ded86bcd6eacad39b5d0ef834fe2138be7d4398f6a57cc`.
- Torvik `super_sked` 2022–2025 (private research only, not redistributed) for `h0`.
- No CBBD or CFBD call was made for this work.

## Hold-out and rule (scored once; same as `research/college_recal`)
- Rows: games with `day ≥ 2026-12-06` (to 2026-12-19) with a DK spread and total (n = 441, 14 date
  clusters). DK lines select the rows only; S1 never sees them.
- **Primary (2 tests: S1 total, S1 margin):** paired per-game `|actual − baseline| − |actual − S1|`
  (positive = S1 better); margin uses all games. Date-clustered percentile bootstrap, 10,000
  resamples, seed 20261226, two-sided bootstrap p, **Holm** across the 2 tests, α = 0.05.
- **PASS** iff Holm p < 0.05, the date-clustered 95% CI lies above 0, **and** the game-clustered
  95% CI lies above 0. Otherwise FAIL. A PASS means "repairs the replica's score error", nothing more.
- **Secondary (no promotion, no Holm):** S1 vs DK MAE; biases; possessions bias/MAE; slope of actual
  on S1; signal slope vs DK; home-margin bias; moneyline log loss of Φ(margin/14.000) vs baseline
  (SD 12.5) and vs DK no-vig; S1h margin MAE, home-margin bias and mean HCA applied.
- **Edge statement:** only a secondary CI vs DK entirely in S1's favour would make it eligible for a
  *new* forward registration. Nothing ships from this test; PAPER / 0u.
