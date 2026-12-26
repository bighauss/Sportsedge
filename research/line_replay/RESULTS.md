# Line replay: where the models were right and wrong, and the recalibration hold-out. PAPER / 0u

`PREREG.md` was committed at 2026-12-26T01:47:29Z (`485beb5c`). The four hold-outs were scored once, at
2026-12-26T01:47:38Z (`holdout/holdout_*.json`). Segment tables below were computed after scoring
(`diagnosis/diag_all_*.json`; fit-half-only tables in `diagnosis/diag_early_*.json`). Aggregates only; no
prices or per-row data are committed. **No edge is found or claimed.** No card, ledger, frozen model or
official weight changed.

Δ = log loss(model or challenger) − log loss(DK multiplicative no-vig); negative = better than DK.
95% CIs are game-clustered bootstraps.

## Rows replayed (DK, two-sided, last snapshot strictly before kickoff)
| Sport | Rows | Games | Dates | Lines from |
|---|---:|---:|---|---|
| NFL props (WL3, no hindsight inactives) | 1,690 | 42 | 2026-11-29 to 12-22 (Weeks 12–15) | harvest, timed |
| NFL game lines (R2) | 167 | 56 | 11-29 to 12-21 | harvest, timed |
| CBB ML/spread/total (replica) | 1,246 | 435 | 11-23 to 12-17 | harvest, timed |
| CBB ML, CBBD archive (diagnosis only) | 1,322 | 1,322 | 11-12 to 12-19 | provider archive, untimed |
| CFB ML (CFB-R replica, not the frozen model) | 3,600 | 3,600 | 2023-09 to 2026-12 | provider archive, untimed |

Excluded by rule: snapshots at or after kickoff, rows timed only by zip file time, one-sided or failed
pairs, non-DK books. 272 CBB rows were dropped because the replica refit had used results from the
capture day. 18 CBB rows were dropped because their side orientation disagreed with the archive line.

## Where the model was right and wrong (full period, after scoring)
| Sport | Model LL / DK LL | Δ model − DK [95% CI] | Segment closest to DK | Segment that lost most |
|---|---|---|---|---|
| NFL props | 0.729 / 0.687 | +0.042 [+0.022, +0.062] | Passing Yards −0.021 [−0.087, +0.047] (n 80); Passing TDs −0.008 | model − DK gap ≥ 0.20: +0.126 [+0.034, +0.214] (n 309); Rush + Rec Yds +0.088; Rushing Yds +0.085 |
| NFL game | 0.700 / 0.659 | +0.041 [−0.004, +0.084] | totals 42–47: −0.038 [−0.112, +0.044] (n 20) | Week 13 +0.101 [+0.026, +0.180]; equal rest +0.067 [+0.012, +0.124] |
| CBB timed | 0.732 / 0.638 | +0.094 [+0.062, +0.127] | totals +0.052 [+0.019, +0.086] | spreads +0.131 [+0.078, +0.188]; home underdogs +0.137 |
| CBB archive ML | 0.612 / 0.505 | +0.107 [+0.081, +0.133] | lines ≥ 12: +0.051 | home underdogs +0.153; lines < 5 +0.144; early season (< 6 games) +0.137 |
| CFB-R ML | 0.600 / 0.531 | +0.069 [+0.059, +0.078] | spreads < 7: +0.020 [+0.008, +0.031] | lines ≥ 14 +0.166; weeks 1–4 +0.158; non-conference +0.149 |

No segment of any sport has a CI wholly below 0. The model never beat DK in a segment that holds up.

What goes wrong, by sport:
- **NFL props:** WL3 without pregame inactives projects low. Its mean P(Over) is 0.421, DK's is 0.497, and
  0.524 went Over. The loss is concentrated where WL3 disagrees most with DK (gap ≥ 0.20) and in rushing
  markets.
- **NFL game:** with 56 games the R2 deficit is not clearly different from 0. R2 leaned away from DK in Week 13
  and lost.
- **CBB:** where the replica is above DK on the home/over side (n 878), its mean P is 0.717 against 0.533
  observed. Its inflated home edge and its spread errors dominate the loss. These are the HCA and over-dispersion defects already documented in
  `research/college_recal/RESULTS.md`.
- **CFB-R:** too compressed (lines ≥ 14: model P 0.635, DK 0.689, observed 0.707) and weakest early in the season and in
  non-conference games. That is expected of a ratings-only replica.

DK calibration (observed frequency − mean DK no-vig P), CI excluding 0: NFL props Receiving Yards Overs
+0.060 [+0.012, +0.104] (n 498, 42 games) and Passing Yards +0.125 [+0.012, +0.232] (n 80). Heavy favourites
won more than the multiplicative no-vig says: CBB archive P 0.9–1.0 +0.047 [+0.034, +0.056], CFB P 0.9–1.0
+0.036 [+0.016, +0.053] and P 0.1–0.2 −0.054 [−0.091, −0.011]. That pattern is the usual favourite–longshot
shape. It concerns how prices are de-vigged, not model skill. NFL game lines: no reliable miscalibration
(n 167).

Open → last-pregame movement vs model direction (descriptive only; not a criterion). Share of moved lines
that moved toward the model: NFL props 0.516 (n 1,170), NFL game 0.561 (n 123), CBB 0.520 (n 483). Every CI
includes 0.5.

## Hold-out (later half; each scored once)
| Sport | n (games) | Challenger | LL challenger / DK | Δ vs DK [95% CI] | Holm p | Verdict | Δ vs uncorrected model |
|---|---|---|---|---|---:|---|---|
| NFL props | 749 (18) | BLEND | 0.6860 / 0.6838 | +0.0022 [−0.0057, +0.0110] | 1.00 | FAIL | −0.053 [−0.080, −0.029] |
| | | MISS | 0.6887 | +0.0049 [−0.0034, +0.0139] | 1.00 | FAIL | −0.051 |
| | | PLATT | 0.6944 | +0.0106 [−0.0020, +0.0228] | 1.00 | FAIL | −0.045 |
| NFL game | 89 (30) | BLEND (w = 0 everywhere) | 0.6800 / 0.6800 | 0.0000 | 1.00 | INSUFFICIENT_N | −0.001 |
| | | MISS | 0.6897 | +0.0097 [−0.0164, +0.0358] | 1.00 | INSUFFICIENT_N | +0.009 |
| | | PLATT | 0.6896 | +0.0096 [−0.0912, +0.1084] | 1.00 | INSUFFICIENT_N | +0.009 |
| CBB | 627 (220) | BLEND | 0.6315 / 0.6308 | +0.0007 [−0.0015, +0.0029] | 1.00 | FAIL | −0.081 [−0.122, −0.042] |
| | | MISS | 0.6331 | +0.0022 [−0.0024, +0.0068] | 1.00 | FAIL | −0.080 |
| | | PLATT | 0.6478 | +0.0170 [+0.0003, +0.0324] | 1.00 | FAIL | −0.065 |
| CFB (untimed) | 2,173 | BLEND (w = 0) | 0.5306 / 0.5306 | −0.0000 | 0.50 | FAIL | −0.071 |
| | | MISS | 0.5302 | −0.0003 [−0.0014, +0.0008] | 0.55 | FAIL | −0.071 [−0.084, −0.058] |
| | | PLATT | 0.5905 | +0.0599 [+0.0477, +0.0721] | 1.00 | FAIL | −0.011 [−0.018, −0.003] |

**Verdict: 0 of 12 challengers pass.** The repairs work only as repairs. Every BLEND/MISS challenger is much
better than the uncorrected model, and PLATT improves the model in props, CBB and CFB. But they do so by moving
toward DK: fitted blend weights are 0 for NFL game lines, CBB ML/spread and CFB, and the best-fitting use of
each model is to defer to the DK price. None is better than DK. PAPER / 0u.

Per-market notes (hold-out, not tests): props MISS on Pass Attempts −0.015 [−0.029, −0.001] (n 35) and
PLATT on Passing Yards. Both are too small to mean anything, and a family of 27 market cells was examined.

## Forward
All 12 challengers are frozen unchanged for forward testing under `FORWARD_PREREG.md`.

## Reproduce (private inputs, scratchpad)
```
python -m research.line_replay.build_nfl_props --nflverse NV --harvest rows_LOCAL.jsonl --out nfl_props_rows_LOCAL.json
python -m research.line_replay.build_nfl_games --history NV/games.csv --harvest rows_LOCAL.jsonl --out nfl_games_rows_LOCAL.json
python -m research.line_replay.build_college --cbb-rows cbb_rows_LOCAL.json --cbb-harvest rows_LOCAL.jsonl \
    --cbb-lines cbb_lines_s2027.json --cfb-games games_202{3..6}.json --cfb-lines lines_202{3..6}.json --out college_rows_LOCAL.json
python -m research.line_replay.run fit|score|diagnose --rows ... --sport NFL_PROPS|NFL_GAME|CBB|CFB ...
```
