# WL3 post-freeze checks (PAPER / 0u; not evidence of an edge)

Run after the freeze commit `03728b76` (2026-12-26 01:18:33 UTC) with the frozen model and params. Nothing here changes WL3 or the forward test.

## Named defects, WL2 → WL3 (Week 16 inputs, nflverse 2026 snapshot `179fb332…`, listed starters, no outs)
| Case | WL2 | WL3 | Note |
|---|---|---|---|
| Blake Corum (LA) carries / rushing yards | 20.1 / 105.7 | 15.7 / 78.7 | team non-QB carries 24.5 (WL2 pool 33.6 incl. QB carries) |
| Sam Darnold (SEA) pass attempts | 23.3 | 27.5 | team attempts 28.3 (WL2 24.5, plain 8-game mean) |
| Matthew Stafford (LA) pass attempts | 27.5 | 29.7 | |

DK lines quoted in the task (Corum rushing 74.5, Darnold attempts 29.5) are not used by the model.

## 2026 Weeks 1–15 box-score holdout (no prices; `holdout_2026_w1_15_outs-*.json`)
Same neutral lines for both models (floor of the player's last ≤ 5 played-game median + 0.5). Δ = log loss WL3 − WL2, 95% game-clustered bootstrap (10,000, seed 20261226). 160 games, Weeks 5–15 (Weeks 1–4 have fewer than 4 team games).

| Set (oracle outs) | n | LL WL2 | LL WL3 | Δ [95% CI] | mean P(Over) WL2 / WL3 / observed |
|---|---|---|---|---|---|
| Receiving + rushing | 5,995 | 0.6594 | 0.6325 | −0.0269 [−0.0385, −0.0152] | 0.403 / 0.417 / 0.409 |
| QB rushing (starter) | 275 | 0.6733 | 0.6342 | −0.0391 [−0.0798, −0.0003] | 0.530 / 0.453 / 0.455 |
| QB passing | 1,088 | 0.6524 | 0.6208 | −0.0316 [−0.0484, −0.0151] | 0.415 / 0.423 / 0.465 |

Per market (receiving + rushing): Receptions −0.034 [−0.050, −0.019]; Rec Yds −0.015 [−0.029, −0.002]; Rush Yds −0.047 [−0.073, −0.023]; Rush + Rec −0.022 [−0.036, −0.008]. Squared error of the mean falls in every primary market (CI below 0 except Rushing Yards with no outs). With **no outs**, receiving + rushing Δ = −0.0250 [−0.0360, −0.0141]; both models then under-project played players (mean 25.3–25.7 vs actual 29.5), so inactive information still matters a lot.

## Burned DK rows (DIAGNOSTIC; `nfl_prop_rows.json` Weeks 12–13 + `caps_w13_15/`, same inputs as WL2's diagnostic)
Private per-row output: scratchpad `wl3work/wl3_diag_*_LOCAL.json`, not committed.

| Set | Props | Games | Blend − DK [95%] | Model − DK | WL2 blend / model − DK |
|---|---|---|---|---|---|
| Receiving + rushing, oracle outs | 1,267 | 39 | −0.0014 [−0.0048, +0.0020] | +0.021 | +0.0003 / +0.054 |
| Receiving + rushing, no outs | 1,267 | 39 | +0.0018 [−0.0027, +0.0065] | +0.055 | +0.0021 / +0.099 |
| QB markets | 292 | 39 | −0.0046 [−0.0123, +0.0031] | +0.007 | +0.0060 / +0.059 |

- Per market, model − DK (WL2 → WL3): Rec Yds +0.028 → +0.005; Receptions +0.073 → +0.026; Rush + Rec +0.048 → +0.008; Rush Yds +0.075 → +0.051; Pass Att +0.053 → +0.007; Completions +0.099 → +0.047; Pass TDs +0.111 → −0.003; Pass Yds −0.025 → −0.024.
- **Defect 5 is only partly fixed on DK-listed props:** mean model P(Over) 0.470 (WL2 0.462) against an observed Over rate of 0.524 and DK 0.496. The box-score calibration is now near unbiased on box-score samples, so the remaining gap is selection on which players and lines DK lists, which box scores cannot reproduce.
- **QB rushing on DK lines remains poor:** 71 starter props, model − DK +0.078 (mean P 0.432, DK 0.497, observed 0.507), even though WL3 beats WL2 on the box-score holdout.
- Every interval includes 0. The model alone is still worse than DK. Nothing is adopted; the forward test in `PREREG_WL3.md` stands as written.
