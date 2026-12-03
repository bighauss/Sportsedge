# NP2 — prop-eligible over/under distribution on locked P1 means (PAPER / 0u / NON_COUNTED)

Pre-registered in 8f8d224 before any run. New files only; locked `models/nfl/props_p1/` is imported read-only.
Aggregates: `np2_results.json`. Ratio lists were fitted on 2023-24 eligible player-games (receiving yards and receptions
4,447; rushing yards 1,942; passing yards 987).

## Verdict: distribution fix VALIDATED (all pre-registered criteria). Edge vs DK: REJECT.
NP2 fixes the over-probability *level*. It does not turn P1 into a usable price: DK is still far better.

### Test A: 2025-2026 eligible player-games, pseudo-line floor(mean)+0.5, week-block bootstrap
| stat | n | realized over | mean P(over) NP2 / P1 | log loss NP2 / P1 | NP2 - P1 (95% CI) |
|---|---|---|---|---|---|
| receiving yards | 3,881 | 0.403 | 0.436 / 0.180 | 0.677 / 0.810 | -0.133 [-0.152, -0.114] |
| receptions | 3,881 | 0.424 | 0.454 / 0.194 | 0.677 / 0.814 | -0.137 [-0.153, -0.121] |
| rushing yards | 1,699 | 0.416 | 0.440 / 0.108 | 0.680 / 0.994 | -0.314 [-0.359, -0.271] |
| passing yards | 892 | 0.497 | 0.512 / 0.573 | 0.694 / 0.705 | -0.011 [-0.020, -0.002] |
Mean gap (NP2 - realized) is +0.015 to +0.033 for every stat, inside the pre-registered +/-0.05. P1's gap is -0.22 to
-0.31 (passing yards +0.08). All NP2 log losses are about 0.68-0.69, a coin flip: the fix gets the level right, but at
these lines NP2 has essentially no discrimination (calibration slopes are unstable and mostly negative).

### Test B: DraftKings closing pairs, Sep 18-29 2026 (894 matched; 650 pre-game eligible)
| | log loss | NP2 - P1 | NP2 - DK | mean P(over) vs realized 0.469 |
|---|---|---|---|---|
| NP2 | 0.746 | -0.167 [-0.217, -0.117] | +0.052 [+0.025, +0.080] | 0.470 |
| locked P1 | 0.913 | - | (P1 - DK) +0.219 [+0.165, +0.271] | 0.202 |
| DK no-vig | 0.694 | - | - | 0.495 |
By stat, NP2 - P1: receiving yards -0.168, receptions -0.143, rushing yards -0.282 (all CIs < 0). Passing yards
+0.023 [-0.014, +0.062] (n=61, no improvement). Paper bets at edge >= 3pp: 730 bets (294 overs), ROI +2.0% [-4.9%,
+8.6%]; not evidence of edge.

## Disclosed changes after run 1
- Test B has only 2 NFL weeks, so a week-block bootstrap has 2 blocks and its CI is degenerate. Run 1 reported
  NP2 - P1 as -0.167 [-0.179, -0.155]. That defect is D9, fixed in evalkit on #654: bootstraps with fewer than 5 blocks
  are refused. The runner now falls back to pair-level blocks and labels them (`bootstrap_unit`). The verdict is the same
  under both. Test A has about 30 week blocks (2025-26 regular season plus playoffs) and is unaffected. The pre-registration didn't fix Test B's bootstrap unit.
- Slice-2 NP1 DK CIs were rerun with the same fix (`../nfl_props/np1_results.json`): NP1 - DK +0.230 [+0.174, +0.284].

## What this means for the locked P1
A5 (from the slice-2 audit) is confirmed and fixable: re-fitting the ratio distribution on pre-game-eligible players
puts P(over) at the right level. It still needs a model-owner versioned change; nothing locked was edited. Even
fixed, P1/NP2 probabilities lose to DK by about 0.05 nats, so they must not be shown as prop EV.
