# NFL D2 margin/total scaling — preregistered proposal (PAPER / 0u)

Registered 2026-12-13, before any Week 14 result. Status: **PROPOSAL — not applied.** Frozen D2
(`research/nfl_drive_sim/params.json`, `drive_sim.py`) is unchanged until this passes and the owner signs off.

## Defect (evidence: `research/nfl_drive_sim/edge_audit_report.json`, PR #745)
Walk-forward holdout, 466 games (2025 REG + 2026 REG before 2026-12-13), frozen params, market =
nflverse consensus lines (not DK):
- Slope of D2 projected total on the market total **0.51** (actual totals 1.08); margin on spread **0.61** (actual 1.15).
- Brier spread 0.2644 vs market 0.2495; total 0.2598 vs 0.2503.
- Largest edges lose: edge > 0.15 ROI −17.6 % spreads, −10.8 % totals; 0.7–0.8 spread picks won 23 % (n = 22).
Reading: D2 shrinks team-strength differences, so its "edges" cluster on big underdogs, unders on high
totals and overs on low totals.

## Proposed change (one candidate, fixed in advance)
Post-simulation affine rescale of each simulated game's margin and total around the league mean,
`m' = c_m · (m − m̄) + m̄`, `t' = c_t · (t − t̄) + t̄`, applied to every simulation draw before pricing.
`c_m`, `c_t` fitted **only** on 2019–2024 REG walk-forward D2 projections against actual results
(least squares of actual on projected), never on 2025+ and never on market lines. No other parameter changes.

## Forward test (decides it)
- Window: 2026 REG weeks 15–18 + 2027 REG weeks 1–8 games, each projected before kickoff with the
  warehouse frozen pregame; no game used in fitting.
- Benchmarks: market = DK two-sided pregame captures (Muse) where present; nflverse consensus otherwise, labelled.
- Primary metric: Brier of P(home cover) and P(over) vs the no-vig market, rescaled D2 vs frozen D2.
- **Pass:** rescaled D2 Brier ≤ frozen D2 Brier on both markets, AND slope of projected total/margin on
  the market line within 0.85–1.15, AND the edge > 0.10 bucket's win rate is not below the 0–0.03 bucket's.
- **Fail / no change:** any of the above missed, or fewer than 150 forward games.
- Until pass: D2 spread/total/team-total/alt edges are labelled disagreement, not edges, on every card.

## Not in scope
Player props (U1), QB adjustments (#736), inactive-workload redistribution — separate proposals.
