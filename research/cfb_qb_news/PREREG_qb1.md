# PREREG QB-1: a CFB QB-change adjustment on top of OA-1 (PAPER / 0u)

This file was committed before any QB-1 number was computed. The owner's go ("Do 1-3", Dec 19 2026) covers building and backtesting only. It does not cover adoption.

## Point-in-time flag
For team T before game g, using only games before g:
- The **incumbent** is T's season-to-date leader in pass attempts.
- The **last starter** is the player with the most pass attempts in T's previous game.
- `qb_new_T = 1` when the last starter is not the incumbent, and T has played at least 2 games.

The source is CFBD `/games/players` (category passing), on the free key.

## Model
- **Base:** OA-1 walk-forward. This is the same code and constants as `research/cfb_opp_adj/screen.py`, refit weekly on games before each week.
- **Challenger:** `pred_QB = pred_OA1 + beta * (qb_new_home - qb_new_away)`.
- **Fitting beta:** least squares of the OA-1 residual on that difference. The fit uses **only 2024 FBS-vs-FBS games**, which is the train set.

## Test
- **Test set:** the 2025 FBS-vs-FBS season. It is untouched while beta is fit.
- **Primary metric:** the paired gain in absolute margin error, OA-1 minus QB-1.
- **Bootstrap:** 10,000 resamples, clustered by week, with seed 20261219.
- **Pass:** the mean gain is above 0 and the 95% CI lower bound is above 0.
- **Secondary (reported only, never gating):**
  - beta itself, and how often the flag fires.
  - The gain on flagged games only.
  - A diagnostic that uses the hindsight starter, labeled `HINDSIGHT_NOT_PIT`.

## What this does not cover
Bowl opt-outs have no free structured source. They stay a manual input through the CFB runner's existing `--injuries` file. A pass here does not cover opt-outs.
