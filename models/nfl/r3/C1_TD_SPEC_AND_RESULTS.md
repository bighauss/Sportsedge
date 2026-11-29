# C1-TD anytime-TD challenger (frozen spec, 2026-11-29)

Unit: player-games (WR/TE/RB with >=3 prior games). Inputs prior games only.

Model per position: Poisson GLM, log(lambda) = b0 + b1*log1p(EWMA rz_opps, HL 6 games, last 16) + b2*log1p(EWMA touches=targets+carries, HL 6). P(anytime TD) = 1-exp(-lambda). For Wk13-18 the coefficients are fit ONCE on 2024-2026 Wk1-12 and frozen.
Data: data/rz_usage @ f1117ac (yardline_100<=20 rushes+targets; absent row = 0), td from nflverse player stats (rushing_tds+receiving_tds).
Baseline P1: TD EWMA HL 8, shrunk K=4 to position mean (WR .30, TE .22, RB .33).

## Dev results (fit 2024 -> test 2025; fit 2024-25 -> test 2026 Wk1-12)
| test | player-games | P1 logloss/Brier | C1-TD logloss/Brier | gain 90% CI (week bootstrap) | weeks better |
|---|---|---|---|---|---|
| 2025 | 5718 | .4261/.1337 | .4125/.1301 | .0136 [.0102,.0166] | 20/22 |
| 2026 | 3354 | .4283/.1336 | .4122/.1296 | .0161 [.0117,.0203] | 11/12 |

By position (pooled tests, logloss): WR n4103 base-rate .4574 / P1 .4299 / C1 .4142; TE n2687 .3848/.3570/.3406; RB n2282 .5730/.5039/.4937.

Reliability (pooled, pred vs obs ±90%): [0,.03) n291 .026/.031±.017; [.03,.06) n1635 .044/.043±.008; [.06,.09) n1167 .074/.067±.012; [.09,.12) n797 .105/.115±.019; [.12,.16) n928 .140/.139±.019; [.16,.20) n861 .179/.171±.021; [.20,.25) n869 .225/.228±.023; [.25,.30) n748 .273/.298±.028; [.30,.40) n1027 .343/.322±.024; [.40,1] n749 .479/.479±.030. All bins within interval.

Not yet done: market benchmark (DK closing no-vig ATD) - no historical DK ATD prices available; starts prospectively Wk13 from Muse captures.

## Grading (DK anytime TD)
Counts: rushing or receiving TD incl. OT. Player must be active; DNP/inactive = VOID. Passing TDs do not count. Return/fumble-recovery/defensive TDs: follow DK house rules (DK counts any TD scored by the player) - ChatGPT to verify and add tests incl. 2+ TDs = single win.
Test set: rows with a pre-game projection; no selection on post-game snaps beyond VOID for inactive.

# C1-recv bootstrap (same rows, week resample)
2024 n3463 gain .94 [.76,1.12] 21/22 wks; 2025 n3594 .76 [.62,.90] 20/22; 2026 n2117 .94 [.73,1.14] 12/12. Earlier .89/.73 were on route-proxy-matched subset (n3433/3573).

# Promotion thresholds (frozen with protocol)
See docs/rules/NFL_PROSPECTIVE_VALIDATION_WK13_18.md. For ATD additionally: beat DK closing no-vig log loss on same player-games or show added information in a stacked model (likelihood-ratio test p<0.1) over >=400 prospective player-games.
