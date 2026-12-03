# Locked NFL props P1 — audit findings (REPORT ONLY; `models/nfl/props_p1/` not edited)

Dec 2 2026. Found while building NP1. None of these are fixed here: the model is locked.

| id | finding | evidence | impact |
|---|---|---|---|
| P1-A1 | Module defaults are the untuned first try (`HL, K = 4.0, 3.0`). The docstring says the tuned values are HL=8, K=1, "set by the caller", but no caller in the repo sets them. | `props_model.py` line 12; repo-wide search finds no code that sets `HL`/`K` | Anyone running `walk()` as-is gets the untuned model, not the one the backtest describes. |
| P1-A2 | Docstring: "QBs: history restricted to games with offense_pct >= 0.5". `walk()` calls `project(..., min_pct=0.0)` (the default), so the restriction is never applied. | `props_model.py` lines 41, 58-66 | QB projections include partial/relief games. On our QB >= 15-attempt population both P1 and NP1 are biased by -16 to -20 passing yards. The backtest JSON reports +4.7. |
| P1-A3 | The backtest population (n=7,925 receiving, 3,054 rushing, 840 passing) can't be reproduced. `walk()` has no usage filter; the JSON names `player_compact` @ fede8d7 and a ">= 3 prior games; QBs >= 15 attempts" rule, which on repo data gives about 29k player-games per stat. | `backtest_2025_2026.json` note vs our run | P1's published MAE can't be verified from repo code. |
| P1-A4 | The backtest note says "No prop lines available historically". PropLine (CC BY 4.0) has about 2 weeks of DK NFL props (Sep 18-29 2026). | odds registry coverage | An edge test is possible, and it was run: see A5. |
| P1-A5 | The P1 distribution layer is badly miscalibrated at DK lines: mean P(over) 0.20 (receiving yards), 0.19 (receptions), 0.12 (rushing yards) vs actual over rates of 0.48 / 0.45 / 0.44. Log loss 0.913 vs DK 0.694. | `RESULTS.md` (DK sanity test, 894 pairs) | P1 probabilities must not be shown as prop probabilities or EV. Projections (means) are fine; P1 beats NP1 on MAE. |

Suggested fixes (for the model owner; each needs its own failing test plus a new version, not an edit to the
locked file): pass HL/K explicitly in the scoring entry point; pass `min_pct=0.5` for QBs; fit the ratio distribution
on the prop-eligible population (or per usage bucket); commit the population filter used for the backtest.
