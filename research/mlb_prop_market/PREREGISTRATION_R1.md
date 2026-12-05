# PREREG R1: Retrosheet-only MLB challenger (lagged batting order, home-plate umpire)

Status: RESEARCH CHALLENGER, PAPER / 0u. Owner per-item go (#57, 2026-12-05). This is not a live change. K1, H1
and H2 stay frozen. Committed BEFORE any 2025 development scoring.

## Data
Retrosheet 2023–2025 season CSVs and the Chadwick crosswalk, pinned in `retro_manifest_2023_2025.json`. All
features are strictly past-only: a game on date D sees only games dated before D. No Statcast, no DK prices, and
no 2026 PropLine rows are used.

## Models (`r1_retro.py`)
- **Starting-pitcher strikeouts**, Poisson with mean BF_hat × p_k, where
  p_k = log5(pitcher K/BF, opponent lineup K/PA, league) × umpire factor.
  - BF_hat: last-10-start mean BF, shrunk to 22.
  - Lineup: the opponent's previous-game starting nine, weighted by expected PA per slot.
  - Umpire: (K_u + M_U·L) / (BF_u + M_U) / L over the plate umpire's past games.
  - Ablations: K_NO_UMP, K_NO_LINEUP (team K/PA), K_BASE (pitcher rate only).
- **Starting-batter P(≥1 hit)** = Σ PA-pmf · (1 − (1 − p)^PA), with p = log5(batter H/PA, opposing starter H/BF,
  league) × park × C_H.
  - The PA pmf comes from slot × home/away tables built from earlier seasons only.
  - Variants: H_LAG10 (mixture over the batter's last-10-start slots; the new feature), H_PREV1 (previous slot, as
    H2), H_POOLED (no slot).
- Constants fixed a priori: M_BAT 200, M_PRIOR 300, M_PIT 300, BF prior 22 (weight 3), last 10, PA cap 7, park
  regression 0.5.
- Fitted on **2024** (history from 2023) only:
  - M_U ∈ {500 … 16000}, by mean Poisson log score;
  - C_H ∈ {0.80 … 1.05}, by H_LAG10 log loss.

## Development (2025, scored once, after the fit; not a market test)
- Strikeouts: mean Poisson log score, plus game-clustered 95% CIs (1,000 reps, seed 20261206) for:
  - umpire gain (FULL − NO_UMP);
  - lineup gain (FULL − NO_LINEUP);
  - FULL − BASE.
- Hits: log loss, plus CIs for LAG10 − PREV1 and LAG10 − POOLED.
- A feature is carried into the frozen forward model only if its 2025 CI excludes zero in its favour. Otherwise it
  is dropped (factor 1 / PREV1). This is the only use of 2025.
- Evaluation universe: actual starters (post-game records). In forward use, starters come from DK-listed props
  (as H2).

## Point in time
Retrosheet is post-game. The current game's plate umpire is usable in forward scoring ONLY with an independently
timestamped pre-quote assignment; otherwise the umpire factor = 1 for that row. Lineup features are lagged
(previous games), so they are always available pre-quote.

## Forward (2027) market test (separate freeze, before collection)
After development, the frozen R1 (with carried features) is scored only on 2027 DK captures that are
independently timestamped, against DK no-vig (POWER_V1) and the frozen K1/H2. The test, its α and its stopping rule
will be fixed in an amendment committed before the first 2027 capture. No exposed 2026 PropLine data will be
rebranded as evidence.

## Result (2025 development, scored once at r1_dev_2025.json; fit on 2024: M_U = 8000, C_H = 0.95)

| Comparison (2025, 95% game-clustered CI) | Estimate | Carried? |
|---|---|---|
| Strikeouts: umpire gain (FULL − NO_UMP), log score | [−0.00121, +0.00083] | **No** |
| Strikeouts: lineup gain (FULL − NO_LINEUP), log score | [−0.00140, +0.00565] | **No** |
| Strikeouts: FULL − BASE (opponent adjustment overall) | [+0.00981, +0.02020] | (not a new feature) |
| Hits: LAG10 − PREV1, log loss | [−0.00030, +0.00022] | **No** |
| Hits: LAG10 − POOLED, log loss | [−0.00221, −0.00109] | (slot vs none; already in H2) |

Decision under the rule above: neither new feature group (home-plate umpire factor, multi-game lagged batting
order) improves 2025 out-of-sample accuracy. With both dropped, R1 reduces to the pitcher/opponent-team and
previous-slot structure that K1/H2 already test. A separate 2027 R1 market test would be redundant, so **R1 is
RETIRED** as a challenger. The pinned Retrosheet/Chadwick data remain available. The 2024 fit grid is in the result
file. 4,573 starter-games and 43,626 batter-games scored.
