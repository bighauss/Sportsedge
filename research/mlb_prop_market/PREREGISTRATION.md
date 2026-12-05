# Preregistration — MLB pitcher strikeouts: K1 vs DraftKings on PropLine closes. PAPER / 0u / NON_COUNTED.

Committed before any PropLine outcome is read and before K1 is priced on this window. Research only. The frozen
`models/mlb/sportsedge_mlb_model.py` is not touched. Adoption is NOT requested; it would still need the owner's
per-item go and preregistered out-of-sample validation beating both the current model and the market.

## Question
K1 (#652; `research/proj_challengers/mlb_pitcher_k/k1.py` at 90e9f19e, git blob e08879a8…, constants fixed a priori)
beat naive baselines on 2025-26 but had no market test, because no free DK strikeout line history existed. Is K1 more
accurate than DraftKings' closing no-vig probability on the same lines?

## Data (fresh: never used to build K1 or to choose anything here)
PropLine `graded-player-props-sample` (CC BY 4.0, attribution PropLine): `mlb_graded_props_14d_part1.csv.gz`
(SHA-256 a0791c16…775e) and `_part2` (caf46488…4a4d), held in the owner's Drive, not committed. An aggregator's
record of DraftKings prices, not an original DK source chain. K1 inputs: sportsdataverse-data `mlb_statcast` 2023-26
(MLBAM upstream), not committed.

## Cohort (fixed; `k1_vs_dk.py cohort`, outcome columns dropped on read; run before this file was committed)
DraftKings `pitcher_strikeouts` Over/Under pairs with equal `closing_point`, both prices, identical `closing_at`
before first pitch, MLBAM player ID. Result: 320 pairs, 171 games, 2026-09-15 to 09-27; excluded 2 unsynchronized,
1 without an MLBAM ID. Lines: 1.5 (2), 2.5 (24), 3.5 (88), 4.5 (98), 5.5 (69), 6.5 (26), 7.5 (10), 8.5 (3).
Market P(over) = POWER_V1 no-vig (frozen v5 `devig_power`).

## Model and settlement
K1 exactly as #652's walk-forward: state from strictly earlier dates; starter = first pitcher used by his team;
P(over L) = sum of K1's pmf above L. Rows whose pitcher did not start that date (DK voids those), two starts on one
date, PropLine voids, exact landings, and rows where PropLine's result differs from Statcast's K count by more than
0.5 are excluded and counted. Result = Statcast K count (independent of PropLine); agreement with PropLine reported.
Rows are keyed by (event, MLBAM ID, closing point, close time), unique, never joined by position.

## Test (k = 1, alpha = 0.05; event-clustered bootstrap, 2,000 reps, seed 20261205; >= 30 events = confirmatory)
- M1: Brier(K1) - Brier(DK no-vig) < 0, with the 95% interval entirely below 0.
Secondary, descriptive only: log loss; mean P(over) vs over rate; K1 mean minus line; calibration by decile; a
fixed 50/50 K1/DK average (not tested, not tuned).

## Reading the result
An M1 fail means K1 is not more accurate than DraftKings on these closes, whatever it does against naive baselines.
A pass is not a validated play, a staking signal or adoption; it would justify forward capture-and-grade testing.
