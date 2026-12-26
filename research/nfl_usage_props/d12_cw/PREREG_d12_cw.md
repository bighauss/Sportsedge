# PREREG: U1-CW, a calendar-week usage-decay challenger for D12 (PAPER / 0u)

Committed **before** any challenger output was computed. Owner go: "Do 1-3" (Dec 19 2026), which authorizes build + backtest, not adoption.

## Defect being fixed
D12: U1 decays a player's usage sums once per game *he plays*. A player returning from absence, or one who changed teams, keeps his old share at full weight.

## Challenger U1-CW
U1-CW uses the same frozen `params.json` with no refit. It makes two changes:

1. **Absence decay.** When a team plays a week and a player whose last team is that team does not appear, multiply all of the player's sums by `lam_player`. This is the same decay as a played game, but with nothing added.
2. **Team change.** When a player first appears for a new team, multiply his sums by `lam_player ** 4` before folding in that game.

Shares are ratios, so absence decay alone does not move them. What it changes is how much the *next* game counts against the old ones.

## Test
- **Population:** U1 walk-forward records, REG weeks only. The window is the 2025 season plus 2026 before 2026-12-13 (U1's own holdout), with players eligible per `fit_eval.eligible`.
- **Primary metric:** pooled paired gain in absolute error of the projected mean, U1 minus U1-CW, over the `rec_yds`, `rush_yds` and `receptions` market rows.
- **Secondary metrics** (reported, not gating):
  - The same gain on the D12 subset: player absent in at least 1 of his team's previous 4 games, or a team change since his last game.
  - Per-market gains.
  - Gains for `targets` and `carries`.
- **Bootstrap:** 10,000 resamples clustered by (season, week), seed 20261219.
- **Pass rule:** mean gain > 0 **and** 95% CI lower bound > 0.

A pass does not adopt U1-CW. It becomes the U1 forward shadow arm alongside U1, and adoption still needs the U1 forward plan (300 graded rows that beat DK no-vig).
