# WL2 diagnostics. **DIAGNOSTIC, NOT EVIDENCE** (PAPER / 0u)

All numbers below come from **burned** DraftKings rows: `nfl_prop_rows.json` (2026 Weeks 12–13) and the Week 13–15 captures (`caps_w13_15/`). WL1 and a second frozen test already used them. The model was frozen at `a94e01d0` (00:58:00 UTC); these runs were made with that model and change nothing in it. Private per-row output with prices: scratchpad `wl2_diag*_LOCAL.json`, not committed.

## Box-score fit (nflverse 2023–2025 REG only, no prices)
- **Mean bias factors (actual / projected, prop-relevant players):** Receptions 0.888, Rec Yds 0.908, Rush+Rec 0.913, Rush Yds 0.924, Pass Yds 0.963, Pass Att 0.955, Completions 0.952, Pass TDs 0.968. Team-level volume is unbiased (att 1.006, car 1.015); the player-level shortfall is volume taken by players outside the roster proxy plus selection on high projections.
- **Counts:** negative binomial size r = 8.14 (Receptions), 18.8 (Pass Attempts, Completions); Pass TDs stay Poisson (MLE).
- **Yards:** empirical actual/projection quantiles in 6 equal-count bins of the projection. A gamma fit (shape rising with the mean, s1 = 0.8–1.7) was worse on the 2025 holdout and is kept only as a reported alternative.
- **2025 holdout (fit 2023–2024, synthetic lines floor(mean)+0.5), log loss WL1 dist → WL2 dist:** Receptions 0.677 → 0.656; Rec Yds 0.693 → 0.660; Rush Yds 0.693 → 0.675; Rush+Rec 0.693 → 0.663; Pass Yds 0.693 → 0.683; Pass Att 0.685 → 0.674; Completions 0.692 → 0.680; Pass TDs 0.688 → 0.688. Full table: `fit_report.json`.
- **GT factor (NOT point-in-time):** team attempts barely move with spread (a ≈ 0.0001 per point); carries +0.43% per point of expected margin. The GT variant changed the diagnostic results by under 0.001.

## Burned DK rows (DIAGNOSTIC)
One capture per (game, player, market), the last one; two-sided only; starter = nflverse starting QB; outs = roster players absent from the box score (an oracle stand-in for the inactive list, not available forward).

| Set | Props | Games | Blend − DK log loss | 95% game-bootstrap | Model − DK | Brier DK / blend / model |
|---|---|---|---|---|---|---|
| Receiving + rushing | 1,269 | 39 | +0.0003 | [−0.0056, +0.0061] | +0.054 | 0.2462 / 0.2463 / 0.2657 |
| QB markets | 292 | 39 | +0.0060 | [−0.0017, +0.0138] | +0.059 | 0.2478 / 0.2508 / 0.2748 |

- Per market, model − DK: Rec Yds +0.028, Receptions +0.073, Rush+Rec +0.048, Rush Yds +0.075, Pass Yds −0.025, Pass Att +0.053, Completions +0.099, Pass TDs +0.111.
- **Without outs** (what a forward game with no inactive list gets): receiving + rushing model − DK +0.099; the blend +0.0021 [−0.0037, +0.0078]. Inactive information matters a lot.
- **Calibration:** the mean model P(Over) is 0.462 against an observed Over rate of 0.523 and a mean DK no-vig of 0.495. On DK-listed players the box-score bias factors over-correct; that selection is not reproducible from box scores alone.
- On the WL1 subset only (Weeks 12–13, 340 primary props), the blend is −0.0017 [−0.0109, +0.0071] and model-only +0.040; WL1 itself had model-only +0.100 on its rec/rush rows.

## Reading
- The fixes remove the gross failures: no starter gets a fraction of a game (projected attempts / DK line ranges 0.83–1.20 over 73 starts), and model-only log loss against DK roughly halves.
- The model is still worse than DK on its own, and the blend shows no information beyond DK on burned rows.
- The forward test in `PREREG_WL2.md` stands as written. Nothing is adopted.

## Known open defects (not fixed; the model is frozen)
- Team volume is the plain mean of the last 8 games. One low-volume game (e.g. a 14-attempt week) pulls the starter's attempts down; there is no opponent or script term in `BASE`.
- Carries concentrate on the lead RB, and when a back is out his share moves to same-role peers in full. Rates use K = 20 shrinkage toward a league role mean, which is weak for yards per carry.
- Low-volume WRs keep small shares, and nothing models a role change.
- Low-mean yardage (QB rushing, WR rushing) uses the lowest projection bin of a distribution fitted on players with a projection of at least 15 yards.
