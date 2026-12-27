# Results: CBB possession simulator. PAPER / 0u, unvalidated

Preregistration and `params.json` were committed first (`936e63f1`); `players_params.json` next (`725d24fc`);
season 2026 was read after that, then 2027. No edge is claimed. DraftKings beats the model wherever both price
the same main line. Card weights and frozen models are unchanged.

## Game model against the plain ratings baseline (SIM minus PLAIN; negative = SIM better)

| Primary comparison | 2026, n = 6,275, 147 dates | Holm p | 2027 to Dec 23, n = 2,747, 53 dates | Verdict |
|---|---|---:|---|---|
| CRPS, full-game total | −0.059 [−0.087, −0.033] | < .001 | −0.097 [−0.181, −0.027] | **PASS** |
| CRPS, full-game margin | −0.025 [−0.050, +0.003] | .114 | −0.046 [−0.100, +0.008] | **FAIL** |
| Win log loss | +0.0016 [−0.0015, +0.0046] | .294 | +0.0042 [−0.0005, +0.0089] | **FAIL** |
| P(overtime) log loss | −0.0035 [−0.0066, −0.0001] | .093 | −0.0134 [−0.0182, −0.0082] | **FAIL** (Holm) |

The gain on totals is about 0.6% of the CRPS. The simulator does not pick winners or margins better than the
same ratings used in a straight line; its value is one consistent set of draws for every market.

| | 2026 SIM MAE / bias | 2026 PLAIN MAE | 2026 real SD / simulated SD | 2026 50 / 80 / 95% cover | 2027 SIM MAE / bias | 2027 PLAIN MAE |
|---|---|---:|---|---|---|---:|
| Margin | 9.74 / +0.35 | 9.74 | 12.5 / 12.8 | 51 / 81 / 95 | 10.92 / −0.36 | 10.90 |
| Total | 13.91 / +0.99 | 13.97 | 17.4 / 16.9 | 48 / 78 / 94 | 14.07 / +0.87 | 14.16 |
| Home team total | 8.80 / +0.67 | 8.79 | 11.1 / 10.7 | 48 / 78 / 94 | 9.32 / +0.25 | 9.30 |
| Away team total | 8.27 / +0.32 | 8.28 | 10.4 / 10.5 | 50 / 80 / 95 | 8.56 / +0.62 | 8.62 |
| First-half margin | 7.62 / −0.13 | 7.62 | 9.7 / 9.4 | 49 / 79 / 94 | 8.14 / −0.89 | 8.10 |
| First-half total | 8.31 / +0.81 | 8.34 | 10.4 / 10.2 | 50 / 79 / 95 | 8.62 / +0.34 | 8.69 |
| Second-half margin | 7.36 / +0.48 | 7.34 | 9.2 / 9.5 | 51 / 81 / 96 | 7.68 / +0.53 | 7.66 |
| Second-half total | 9.90 / +0.18 | 9.89 | 12.6 / 11.8 | 47 / 77 / 93 | 9.80 / +0.53 | 9.80 |
Bias is projection minus result. Second half includes overtime.

**Overtime.** Simulated rate .038 (2026) and .029 (2027); real .052 and .043. The simulator still makes too few
regulation ties. Splitting the last-minute cells at three down and letting shooting vary there by margin raised
the tuning-season rate from .034 to .041; the rest is unexplained. Overtime prices from it are too low.

**Second-half totals** have too little spread (simulated SD 11.8 against 12.6 real) and a slope of .83 and .71.

## Against DraftKings (2027 only; last capture before tip, at most 30 hours before; 20 dates)

| Market | n | SIM | DraftKings | SIM minus DK [95% CI, dates] |
|---|---:|---:|---:|---|
| Spread, MAE | 675 | 9.16 | 8.72 | +0.45 [+0.22, +0.74] |
| Total, MAE | 675 | 13.36 | 12.93 | +0.43 [+0.19, +0.68] |
| Home team total, MAE | 633 | 8.12 | 7.94 | +0.19 [−0.01, +0.38] |
| Away team total, MAE | 633 | 8.29 | 7.97 | +0.33 [+0.09, +0.57] |
| First-half spread, MAE | 597 | 7.27 | 6.99 | +0.28 [+0.17, +0.46] |
| First-half total, MAE | 597 | 8.11 | 8.06 | +0.06 [−0.05, +0.16] |
| Moneyline, log loss | 615 | 0.5059 | 0.4896 | +0.0163 [+0.0050, +0.0291] |

These rows overlap the Dec 6-19 window that the LIN and S1 tests had already read. One capture file (Dec 2,
40 games) lists the away team first; `dk.py` finds such files from DraftKings' own team totals and turns them
round. Before that repair the table wrongly showed the model ahead on spreads and moneylines.

## Players (SIM against the mean of the last 10 games, at the proxy line floor(mean) + 0.5)

| Market | 2026 log loss SIM / trailing (n = 90,282) | difference [95% CI] | 2027 log loss (n = 33,126) | difference | 2026 MAE SIM / trailing | Verdict |
|---|---|---|---|---|---|---|
| Points | 0.676 / 0.691 | −0.015 [−0.017, −0.013] | 0.672 / 0.691 | −0.019 [−0.023, −0.015] | 4.26 / 4.30 | **PASS** |
| Rebounds | 0.660 / 0.681 | −0.021 [−0.024, −0.019] | 0.653 / 0.682 | −0.030 [−0.035, −0.025] | 1.79 / 1.85 | **PASS** |
| Assists | 0.646 / 0.671 | −0.025 [−0.028, −0.022] | 0.641 / 0.681 | −0.039 [−0.046, −0.034] | 1.08 / 1.10 | **PASS** |
| Threes | 0.553 / 0.568 | −0.014 [−0.016, −0.012] | 0.561 / 0.579 | −0.017 [−0.022, −0.013] | 0.76 / 0.75 | **PASS** |
| Pts + Reb + Ast | 0.677 / 0.690 | −0.013 [−0.016, −0.011] | 0.669 / 0.689 | −0.020 [−0.024, −0.016] | 5.47 / 5.56 | **PASS** |
| Pts + Reb | 0.678 / 0.691 | −0.013 [−0.015, −0.011] | 0.669 / 0.689 | −0.020 [−0.023, −0.016] | 5.15 / 5.22 | **PASS** |
| Pts + Ast | 0.678 / 0.690 | −0.012 [−0.014, −0.010] | 0.672 / 0.690 | −0.019 [−0.023, −0.015] | 4.57 / 4.61 | **PASS** |
| Reb + Ast | 0.662 / 0.685 | −0.024 [−0.026, −0.021] | 0.652 / 0.684 | −0.033 [−0.037, −0.029] | 2.29 / 2.37 | **PASS** |

All eight pass (Holm p < .001 on 2026). Double-doubles are under-predicted: 0.029 against 0.036 real in 2026 and 0.026
against 0.030 in 2027; log loss 0.119 against 0.156 for the season's own rate used in hindsight. Threes: MAE is slightly worse than
trailing (.757 against .755). 80% intervals cover 77% for points and 75% for Pts + Reb + Ast. Minutes MAE 5.0. Which players are listed
comes from that game's box score (who is on the roster), not who played.

## DraftKings rows priced from the joint draws

| Market | Rows / games | SIM log loss | DK no-vig log loss | SIM minus DK [95% CI, games] |
|---|---|---:|---:|---|
| Alt Spread full game | 5,494 / 240 | 0.5898 | 0.5589 | +0.031 [+0.008, +0.052] |
| Alt Team Total first half | 208 / 7 | 0.5669 | 0.5441 | +0.023 [−0.026, +0.072] |
| Alt Team Total full game | 1,823 / 51 | 0.6298 | 0.5943 | +0.036 [+0.007, +0.064] |
| Alt Total full game | 5,701 / 245 | 0.6573 | 0.6366 | +0.021 [+0.002, +0.039] |
| Moneyline first half | 557 / 557 | 0.5288 | 0.5178 | +0.011 [−0.002, +0.022] |
| Moneyline full game | 615 / 615 | 0.5070 | 0.4896 | +0.017 [+0.002, +0.033] |
| Spread first half | 597 / 597 | 0.7090 | 0.6934 | +0.016 [−0.000, +0.032] |
| Spread full game | 675 / 675 | 0.7209 | 0.6924 | +0.028 [+0.011, +0.047] |
| Team Total first half | 682 / 342 | 0.7043 | 0.6945 | +0.010 [−0.003, +0.023] |
| Team Total full game | 1,266 / 633 | 0.7139 | 0.6910 | +0.023 [+0.012, +0.034] |
| Total first half | 597 / 597 | 0.6993 | 0.6938 | +0.006 [−0.006, +0.017] |
| Total full game | 675 / 675 | 0.7138 | 0.6934 | +0.020 [+0.007, +0.035] |

`price_board` priced 18,917 team-market rows and refused 902 (missing side, or a broken ladder). DraftKings is better in
every market, and the interval excludes zero for all full-game ones.

**Player ladders (one-sided "N or more").** 4,391 rows: 336 names not in that box score, 132 void (did not play), 3,922 scored, 66 games.

| Market | Rows / games | Hit rate | SIM P | DK implied P | SIM log loss | DK raw | DK scaled in hindsight | SIM minus scaled DK [95% CI] |
|---|---|---:|---:|---:|---:|---:|---:|---|
| Assists | 483 / 60 | 0.400 | 0.342 | 0.463 | 0.6204 | 0.6379 | 0.6294 (x0.87) | −0.009 [−0.037, +0.021] |
| Points | 735 / 65 | 0.446 | 0.362 | 0.502 | 0.6446 | 0.6427 | 0.6384 (x0.91) | +0.006 [−0.016, +0.031] |
| Pts + Ast | 468 / 56 | 0.466 | 0.366 | 0.515 | 0.6619 | 0.6485 | 0.6418 (x0.90) | +0.020 [−0.007, +0.045] |
| Pts + Reb | 528 / 54 | 0.475 | 0.367 | 0.518 | 0.6833 | 0.6699 | 0.6643 (x0.91) | +0.019 [−0.014, +0.057] |
| Pts + Reb + Ast | 585 / 58 | 0.468 | 0.347 | 0.507 | 0.6631 | 0.6448 | 0.6411 (x0.93) | +0.022 [−0.016, +0.062] |
| Rebounds | 679 / 59 | 0.474 | 0.371 | 0.486 | 0.6613 | 0.6445 | 0.6440 (x0.97) | +0.017 [−0.015, +0.052] |
| Threes | 444 / 59 | 0.387 | 0.372 | 0.486 | 0.6132 | 0.6413 | 0.6182 (x0.81) | −0.005 [−0.034, +0.022] |
| ALL | 3,922 / 66 | 0.448 | 0.361 | 0.497 | 0.6510 | 0.6469 | 0.6415 (x0.91) | +0.009 [−0.014, +0.033] |

No difference from DraftKings is shown in any player market, in either direction. The model is too low on listed players: the 383
matched ones averaged 12.15 points against 11.61 projected and played 28.5 minutes against 27.4, though it is unbiased over all
eligible players. A likely reason is that lineup news reaches the board and not the model. Read as bets, this would produce false
"No" sides. Projections above 17 points ran about 2 too high in 2027 (not in 2026).

**Same-game pairs** at DraftKings' main total (675 games):

| Pair | Joint P from the draws | Product as if independent | Happened | Log loss, joint minus product [95% CI] |
|---|---:|---:|---:|---|
| Favourite wins + its team total over | 0.440 | 0.376 | 0.430 | −0.006 [−0.017, +0.006] |
| Game over + favourite's team total over | 0.407 | 0.262 | 0.370 | −0.029 [−0.053, −0.003] |

## Ablations (MAE gain from the group, 2026 then 2027; positive = helps)

| Group | Margin 2026 | Margin 2027 | Total 2026 | Total 2027 | Keep? |
|---|---|---|---|---|---|
| All components | +0.005 [−0.014, +0.022] | +0.017 [−0.020, +0.057] | +0.017 [−0.023, +0.056] | +0.079 [−0.005, +0.188] | no |
| Shot location | −0.004 [−0.014, +0.006] | +0.017 [−0.000, +0.033] | −0.020 [−0.043, +0.002] | +0.025 [−0.010, +0.060] | no |
| Turnovers and rebounds | +0.005 [−0.014, +0.022] | +0.017 [−0.020, +0.057] | +0.021 [−0.017, +0.058] | +0.062 [−0.013, +0.151] | no |
| Fouls and free throws | +0.006 [+0.001, +0.011] | +0.005 [−0.003, +0.013] | −0.002 [−0.021, +0.016] | +0.035 [+0.005, +0.067] | margin only |
| Rest | +0.001 [−0.009, +0.009] | +0.010 [−0.005, +0.025] | +0.004 [−0.009, +0.017] | −0.019 [−0.035, −0.002] | no |

Only fouls and free throws, for margin, meet the rule, and the gain is 0.006 points. The composite of all four
factors and shot locations does not clear it over the direct efficiency rating, so the simulator's use of it
(weight .46, set in tuning) adds realism but no proven accuracy. Shot location shows no reliable help, and rest
made 2027 totals slightly worse. Neither is recommended.

## Found and repaired while finishing
- The unfinished code let turnover and shooting tables vary by margin in all minutes. Those tables mostly held team
  strength, so simulated margins had an SD of 15 against 12 real. They now vary by margin only in the last three minutes.
- Real margins run back toward the pregame number (half-to-half residual covariance −17 with well-measured teams). A
  fitted lean in shooting reproduces that and the margin variance together.
- Possession length and shooting depend on whether the other team just scored. Leaving that out made totals too wide.

## Departures from the plan
- The first 2027 game run stopped with an error in the DraftKings block (rows missing a price) before printing anything; it was
  repeated with the same seed and parameters.
- The away-first capture file was found after the first 2027 DraftKings table looked too good. The repair uses DraftKings' own
  lines only. The preregistered primary numbers do not use DraftKings and did not change.
- The home-court term in the baseline and the simulator's margin was added on tuning seasons, before the preregistration.
- `build.py` was assembled afterwards from the steps that made the ratings. A clean single pass gives the same games and exactly the
  same pregame rates; player rows differ by 35 of 1,060,522 (one game without a paired rate row, which was never scored).

## Not done, and why
- No first-half player lines, steals, blocks or player turnovers.
- No injury input: no free official feed. A caller may pass the players known to be active.
- No two-sided DraftKings player props exist in the archive, so no no-vig comparison was possible.
- Not connected to the card, a live schedule or the forward ledger.
