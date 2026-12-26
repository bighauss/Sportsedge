# PREREG WL3: workload prop challenger fixing WL2's open defects, forward test vs DraftKings (PAPER / 0u)

Written 2026-12-26 ~01:18 UTC, before the WL3 freeze commit. At this commit no WL3 probability exists for any forward (2026 Week 16+) prop, the WL3 author has not opened any Week 16+ DraftKings capture, and no WL3 model has been run on 2026 box scores except to print projections for LA and SEA (Week 16) as a defect check. WL3 is a **new challenger**; WL2 (`research/nfl_props_wl2/`, frozen at `a94e01d0`) and its forward test are untouched and keep running.

## What WL3 changes (defects listed in `research/nfl_props_wl2/DIAGNOSTIC.md`)
1. **RB rushing over-projection.** The team carry pool holds **non-QB carries only**. QB carries (kneels, scrambles and designed runs; nflverse box scores do not tell them apart) leave the RB pool. Shares come from the games a player played, shrunk toward a role prior, then rescaled only partway toward a fitted coverage (`gamma` < 1), so an out's share is not handed over in full and a returning back takes share back. Yards-per-carry shrinkage is fitted (K = 160 carries, WL2 K = 20) and its league prior uses non-QB carries.
2. **Team volume.** Exponentially weighted, winsorized team-game totals shrunk toward the point-in-time league mean, times an opponent-allowed factor (WL2: plain mean of the last 8 games).
3. **Low-volume WR allocation.** Shares are estimated on played games with a role prior and the coverage rescale; mean calibration is linear (`a + b * raw`) instead of one multiplicative factor.
4. **QB rushing near-zero lines.** A separate per-start model for the designated starter (his starts this season, shrunk to the league starter mean), with an additive empirical distribution of (actual − mean) fitted on starting QBs, so means near or below zero are handled. DK "Rushing Yards" for the starter is scored with it.
5. **Mean-bias overcorrection.** WL2 multiplied every mean by 0.89–0.92. WL3's linear calibration is near identity for receiving and rushing because the volume and share changes remove most of the raw bias (fitted slopes 0.99–1.05).

All parameters come from `research/nfl_props_wl3/fit.py`, **fitted only on nflverse `stats_player_week` 2023, 2024 and 2025 REG box scores** (plus `games.csv` for the starting QB and opponent). No DraftKings or other price data is read by the fit. Every rate, share and volume uses weeks strictly before the target week.

## Development check (done before freeze; fit 2023–2024, scored on 2025)
Neutral synthetic lines (below), oracle outs, 208 games. WL2 uses its frozen params, which were fit on 2023–2025, so WL2 is in-sample here. Δ = log loss WL3 − WL2: receiving + rushing −0.0185 [−0.0271, −0.0102] (n 7,868); QB passing −0.0201 [−0.0318, −0.0081]; QB rushing −0.0438 [−0.0752, −0.0128]. File: `dev_2025_report.json`.

## 2026 box-score holdout (model accuracy only; run once, after the freeze commit)
- Data: nflverse `stats_player_week_2026.csv`, Weeks 1–15; no prices.
- Line per (player, market) = floor(median of his last ≤ 5 played games this season, ≥ 3 games) + 0.5, the same for both models. Minimum lines as in `holdout.py`.
- Both models with the nflverse listed starter; outs = roster players absent from the box score (oracle, primary of this check) and no outs (secondary).
- Statistic: Δ mean log loss WL3 − WL2 per set (receiving + rushing; QB rushing; QB passing) and market, and Δ squared error of the mean; 95% game-clustered bootstrap, 10,000 resamples, seed 20261226.
- This is **descriptive**. It does not change the model, the forward test or any card.

## Forward test (same primary as WL2)
- **Eligible games:** 2026 regular-season Weeks 16–18 games whose kickoff is **after the WL3 freeze commit time**. LA@SEA (kickoff 01:15 UTC Dec 26) is excluded.
- **Prices, one capture per prop, market probability, outcomes, inputs:** exactly as `PREREG_WL2.md` and `FREEZE_WL2.md` ("Data", "Forward inputs"): DK two-sided props from the owner's permitted routes, last capture before kickoff, proportional no-vig, nflverse `stats_player_week_2026.csv` outcome (push / DNP excluded and counted), starters from a point-in-time designation or the pinned pregame `games.csv`, outs only from a pregame inactive list (else none). Price files stay private (`*_LOCAL*`).
- **Primary set:** Receptions, Receiving Yards, Rushing Yards (incl. QB starters, scored with the QB rushing model), Rush + Rec Yards. **Secondary (descriptive):** Passing Yards, Pass Attempts, Completions, Passing TDs.
- **Blend:** p = 0.25·model + 0.75·DK no-vig (not tuned). **Primary statistic:** Δ = mean log loss(blend) − mean log loss(DK no-vig), game-clustered bootstrap, 10,000 resamples, seed 20261226, 95% percentile interval.
- **WL3 rule:** n ≥ 300 unique primary props and the upper bound < 0; otherwise FAIL, or INCONCLUSIVE if n < 300.
- **Family with WL2 (Holm).** WL3 runs alongside WL2 on overlapping DK props, so the two tests form one family. For each, one-sided bootstrap p = share of resamples with Δ* ≥ 0 (same seed). Holm step-down at one-sided α = 0.025 (the level of the 95% two-sided rule): the smaller p must be < 0.0125, the larger < 0.025. **WL3 PASSes only if its own rule holds and Holm rejects it.** WL2's verdict under its own prereg is not changed by this document; the family result is reported beside it (`evaluate.py HOLM`). Holm is valid under any dependence between the two tests. Each test uses its own preregistered eligible games.
- No interim looks that change anything; the verdict is read once, after the last eligible regular-season game is graded.

## Burned data
`nfl_prop_rows.json` (Weeks 12–13), `caps_w13_15/` and the `wl2_diag*_LOCAL.json` outputs were used by WL1, a second frozen test and WL2. WL3 may run them **after the freeze** for diagnosis only, labeled DIAGNOSTIC, not evidence. They were not used to design or fit WL3 (disclosed: before writing WL3 the author read WL2's committed DIAGNOSTIC.md and printed 14 burned WL2 diagnostic rows for Blake Corum and Sam Darnold from `wl2_diag*_LOCAL.json`; no other burned row was opened and no WL3 parameter was chosen from them).

## Use
PAPER / 0u. A PASS would show the blend added information beyond DK on these props; it is not a betting certification, and no card, weight or promotion change follows without separate signed review (RISK_POLICY.md, Issue #10). No official NFL weight changes (weights frozen through Week 18).
