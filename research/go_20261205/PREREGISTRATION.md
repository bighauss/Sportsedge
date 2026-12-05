# Owner GO items, Dec 5 2026: CBB pace shrinkage and CFB key numbers 3/7

PAPER / 0u / NON_COUNTED. Research only. Committed BEFORE any result was computed.
Nothing here changes a production runner, the frozen engine (`engine/sportsedge_v5.py`,
SHA-256 `72ccaad7…e02f`, imported read-only for POWER_V1 de-vig), any SD, or any blend weight.
A pass here is NOT adoption; adoption needs Isaac's word after out-of-sample proof vs BOTH the
current model and the market.

## Shared rules
- De-vig: POWER_V1 (`engine.sportsedge_v5.devig_power`) for every two-sided price.
- Uncertainty: date-clustered (CBB) / week-clustered (CFB) bootstrap, 2,000 resamples, seed 20261205,
  refuses fewer than 5 clusters. Family-wise α = 0.05/k; k is stated per item below.
- Pricing exclusions (Tennessee Volunteers, all Illinois college teams, Hawai'i @ Northern Illinois)
  are removed from every ROI figure. Distribution-accuracy metrics (MAE/Brier) use the full sample
  and are reported with and without exclusions where they differ.

## Item 1 — CBB pace shrinkage (totals only)
Data: sportsdataverse ESPN men's college basketball team box scores + schedules (free, public),
seasons 2024 (league prior only), 2025 (fit k), 2026 (holdout), 2027 to date (second holdout).
Market: DraftKings totals from Rocky's #57 captures only (`models/cbb/lines/board_2026-11-21_0914CT_CBB.csv`,
`board_2026-11-24_operator_transcript.csv` (section main, FG), `board_2026-11-25_0900CT_operator_transcript.csv`,
and the #57 inline CSV `cbb_lines_20261202_close.csv`, comment 7362503330).

Current (baseline) projection: strictly-prior-date, same-season team means.
possessions = FGA − OREB + TOV + 0.475·FTA, averaged across both teams, scaled to 40 minutes
(OT = 5 min). game pace = pace_h + pace_a − league pace; eff_h = ORtg_h + DRtg_a − league eff (pts/poss);
total = pace × (eff_h + eff_a). A team with no prior game uses the league value.
League value: same-season prior-date mean once ≥ 100 prior games exist, else prior season's final mean.

Changed projection: pace_team = (n·raw + k·league)/(n + k), n = team's prior games. Efficiency untouched.
k is chosen ONCE on season 2025 from {0,1,2,3,4,6,8,12,16,24} by total MAE over games where both teams
have n ≥ 1, then frozen. Holdout tests on 2026 (k = 2 tests: early = min(n_h,n_a) ≤ 5, and full season),
α = 0.025 each, on paired absolute-error difference (changed − current). 2027-to-date is reported, not tested.
Market comparison (DK sample, tiny, diagnostic): MAE of projection vs line, Brier of P(over) under
Normal(total, sd_total = 17.0, the existing `cbb_pricing` value, unchanged) vs POWER_V1 no-vig over
probability; flat-1u ROI at the DK price on the side with positive EV. Pushes excluded.
Pass condition for "improves on current": holdout MAE difference CI upper bound < 0 in the tested split.
Pass condition for "beats market": model Brier < market Brier with CI excluding 0 on the DK sample —
expected to be underpowered; failure to show it means NOT eligible for adoption.

## Item 2 — CFB key numbers 3 and 7
Data: cfbfastR-data (free, public) schedules 2018–2025 (finals, neutral site, pregame Elo) and
`betting/parquet/cfb_line_odds.parquet` (multi-book spreads/moneylines; closing-vs-opening status not
verified; spread prices mostly absent). FBS vs FBS games only. Train 2018–2022, test 2023–2025.
Note: the operative CFB blend (0.30 fit + 0.20 SP+ + 0.50 market) cannot be rebuilt here — CFBD and SP+
are not reachable from this environment — so the key-number transform is tested on two free margin
centers: (A) Elo-linear (margin = a + b·Elo diff + h·non-neutral, OLS on train) and (B) market-centered
(μ = −home spread). σ = train residual SD for each center; unchanged between arms.
Current: integer margin pmf from Normal(μ, σ) on unit bins, zero bin removed (no ties), renormalized.
Changed: bins |m| = 3 and |m| = 7 multiplied by (1 + w3), (1 + w7); w fit by maximum likelihood on train
over a 0.05 grid in [0, 1.5]; frozen before test.
Targets on test: P(home covers | no push) at the game spread, P(home wins). Metrics: Brier, log loss;
full sample and near-key subsample (|spread| ∈ {2.5, 3, 3.5, 6.5, 7, 7.5}). Tests: k = 4
(cover full, cover near-key, ML full, ML near-key) on center A, α = 0.0125 each, paired Brier difference.
Market baselines: cover P = 0.5 (prices absent, symmetric −110 assumed and labelled); ML = POWER_V1 no-vig
of the same book's two-sided moneyline.
