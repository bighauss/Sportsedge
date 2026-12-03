# Pre-registration: controlled feature ablations vs DraftKings and the frozen v2.3 checkpoint
Written and committed **before** any of these runs (2026-12-02, ~22:15 CST). PAPER / 0u / NON_COUNTED. Dev seasons only (2024-25, 2025-26).
The spent 2026-11-10..12-01 holdout and the 2026-27 season are never loaded.

## Common design
* **Target:** the market residual = actual − closing line. Margin uses −spread_home; total uses the closing total. One sportsbook per row: DraftKings if present, otherwise ESPN BET. Books are evaluated separately.
* **Base model (B0):** walk-forward ridge with weekly refits, prior games only, λ=1e-3 on the intercepts, and starting 2025-01-01. Inputs: intercept, home flag, and (v2.2 frozen prediction − market). This equals the v2.3 "model_disagreement" variant.
* **Each experiment (Ek):** B0 plus exactly ONE new input. Nothing else changes.
* **Benchmarks on identical rows:**
  1. The DraftKings close (residual = 0).
  2. The frozen v2.3 checkpoint `full_lam200` (tag `cbb-challenger-v23-checkpoint-20261202`).
  3. B0.
* **Segments:**
  * S1: 2025-26 DraftKings, Dec 15+ (primary).
  * S2: 2025-26 DraftKings, Nov 17–Dec 14 (early).
  * S3: 2024-25 ESPN BET, Jan 1+ (secondary book, kept separate).
* **Metric:** MAE of the margin (or total) prediction, with a paired day-block bootstrap 95% CI (2000 reps, seed 20261202) for Ek − DK, Ek − v2.3ckpt and Ek − B0.
* **ACCEPT only if all of these hold:**
  * In S1, the CI upper bound is < 0 against B0, against v2.3ckpt AND against DK.
  * S2 and S3 are not significantly worse than B0 (CI lower bound ≤ 0).
  * Otherwise the feature is **REJECTED**, and the rejection is recorded with its numbers.
* No hyper-parameter search. Each input is defined below and is used once.

## Experiments
| id | input (home − away unless stated) | market | data / point-in-time |
|---|---|---|---|
| E1 player value | Δ roster BPM: minutes-weighted, shrunk (bpm·min/(min+250)) prior-season box BPM of the current roster, minus the team's own prior-season value | margin | sportsdataverse `mbb_player_value` S-1 + ESPN roster S (roster snapshot has no capture timestamp; caveat) |
| E2 roster continuity | returning-minutes share (S-1 minutes of S roster players at the same team / team S-1 minutes) | margin | sportsdataverse box S-1 + roster S |
| E3 opponent-adjusted efficiency | (efficiency-model margin − market). The efficiency model is a walk-forward ridge on points per 100 possessions (off/def/HCA) × walk-forward pace prediction | margin | ESPN box possessions (`poss40`), prior games only |
| E4 possession / pace | (pace × efficiency total − market total) | total | same |
| E5 early-season shrinkage | (HB margin − market), using the hierarchical-Bayes module at the fixed default b=0.8, τ=4. Applies to S2 only (HB exists only for 2025-26 early), with the coefficient fit walk-forward inside 2025-26 (min 150 prior rows) | margin | `research/cbb_hb_early` |

For E5, S1/S3 are not applicable. Its accept rule applies to S2 (CI upper < 0 vs B0, v2.3ckpt and DK).
Hypothesis for every experiment: the input carries information that is not in the DraftKings close. Null: it does not. Under the null, Ek − DK ≥ 0.
