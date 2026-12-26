# Preregistered Validation Design: PGA Top-K Tie-Symmetric Dead-Heat Shares (Slow Track)

- **Date**: 2026-12-23
- **Sport**: PGA (research-only, PAPER / 0u, zero families validated)
- **Frozen baseline**: `models/pga/tournament_sim.py` (git blob SHA-1 `0d9ff5535eb5e4c7eabf16de6b929293b3f96e79` — **untouched**)
- **Companion determinism wrapper**: `models/pga/tournament_sim_wrapper.py` (input-order canonicalization only; zero probability change)
- **Status**: PREREGISTERED DESIGN ONLY (no model-parameter promotion, no wagering, no holdout spend)

## 1. Observed Defect & Why This Is a Model Change

In frozen `models/pga/tournament_sim.py:77-85`, `simulate()` computes `win_tie_fraction` symmetrically across tied leaders (`1 / len(winners)`), but computes `top5`, `top10`, and `top20` via `for pos, pid in enumerate(ranked, 1): if pos <= top: counts[pid]['top' + str(top)] += 1`. Because `ranked` is sorted by `(score[pid], pid)`, any tie spanning the boundary of rank `K` (5, 10, or 20) awards 1.0 credit to lexicographically earlier `player_id` values and 0.0 to later ones.

Because replacing binary alphabetical boundary tie-breaking with fractional dead-heat shares changes predicted `top5`/`top10`/`top20` probabilities whenever exact ties occur (especially under integer-rounded or discrete score realizations), this constitutes a **model change** and follows the slow track: preregistered validation design and out-of-sample evaluation before any versioned challenger promotion.

## 2. Candidate Specification (Versioned Challenger Only)

In a future isolated challenger module (never editing frozen `models/pga/tournament_sim.py`):

1. Group `ranked` into contiguous tie bands `[i, j)` where `abs(score[ranked[k]] - score[ranked[i]]) < 1e-10`.
2. For each `K in (5, 10, 20)`:
   - If `j <= K`: every player in `[i, j)` receives `1.0`.
   - If `i < K < j`: every player in `[i, j)` receives `(K - i) / (j - i)` (exact dead-heat rule).
   - If `i >= K`: every player in `[i, j)` receives `0.0`.
3. Keep `win_tie_fraction`, cut logic, and RNG draw schedule identical to the canonicalized baseline so the sole treatment variable is top-K tie attribution.

## 3. Preregistered Validation Protocol

### 3.1 Synthetic Invariance & Conservation Checks (Gate 0)
- **Player-ID relabeling symmetry**: Relabeling identical-skill players (e.g., swapping `A` and `Z`) must yield identical expected `top5`/`top10`/`top20` shares within Monte Carlo SE (and exact equality under zero-variance or deterministic tie fixtures).
- **Mass conservation**: For every simulation draw with at least `K` finishers, `sum_p topK_share(p) == K` exactly (within floating-point tolerance `1e-9`).

### 3.2 Historical Chronological Out-of-Sample Evaluation (Gate 1)
- **Data requirement**: Authenticated, point-in-time pregame strokes-gained inputs (`PREGAME_VERIFIED`) + official tournament leaderboards with exact dead-heat settlement flags (currently blocked pending authorized DataGolf / market inputs per `frozen_baselines_20261115.json`).
- **No lookahead / no holdout spend**: Strict chronological split by tournament start UTC; zero post-tee-time features.
- **Metrics**: Proper scoring rules (Brier score and log-loss against dead-heat settled fractional payouts for Top 5 / Top 10 / Top 20), reliability calibration by decile, and paired block-bootstrap confidence intervals vs. canonicalized frozen baseline.
- **Acceptance criteria**: Non-inferior or strictly improved Brier/log-loss on dead-heat-settled Top 5/10/20 markets, zero conservation violations, and independent audit sign-off before any challenger promotion. Still PAPER / 0u.
