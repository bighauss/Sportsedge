# MLB plate-appearance simulator: results

PAPER / 0u, NON_COUNTED. A forecast test, not an edge and not a validation against DraftKings. Rules fixed beforehand in PREREGISTRATION.md
(amended once, before any holdout score). 2025 and 2026 were each scored once, 2,000 draws a game, code at commit caa1353.
**A confirmed lineup is assumed:** the actual starting nine, catcher, starter and plate umpire were used.

## Verdict
- **Pitcher and batter props: 12 of 12 registered markets beat their baseline in both years.** The baselines are plain (own history, or
  the repo's strikeout projection), not a sportsbook.
- **Game markets: 1 of 7 passed** (first-five moneyline). Moneyline, run line, total, team total, F5 total and NRFI are level with or
  slightly better than the native negative-binomial method, not reliably better. All beat plain league averages except NRFI (2025) and
  F5 total (2025).
- **Same-game pairs: 4 of 6** joint probabilities beat multiplying the two parts.
- **DraftKings is still better on strikeouts** (+.025 log loss [+.003, +.050]) and not separable on hits (+.001 [-.002, +.004]) or
  total bases (+.004 [-.002, +.010]).
- **Known fault:** the simulator projects about 0.1 runs per team too many in every year from 2024 (total +0.2; over 8.5 said 51.6%, happened
  49.0%). It was visible in 2024 and was not tuned away; a fix must be registered and tested on 2027 games.

## Holdout: probabilities
Log loss, lower is better; differences are model minus baseline with a whole-day bootstrap 95% interval. PASS = below 0 in both years.

| market | baseline | 2025 n | said / happened | log loss | minus baseline [95%] | 2026 n | said / happened | log loss | minus baseline [95%] | verdict |
|---|---|---|---|---|---|---|---|---|---|---|
| ML_HOME | native | 2,430 | 0.524 / 0.543 | 0.6796 | -0.0000 [-0.0041, +0.0041] | 2,429 | 0.523 / 0.529 | 0.6781 | -0.0053 [-0.0093, -0.0013] | FAIL |
| RL_HOME-1.5 | native | 2,430 | 0.347 / 0.356 | 0.6392 | -0.0012 [-0.0047, +0.0027] | 2,429 | 0.347 / 0.361 | 0.6459 | -0.0035 [-0.0072, +0.0002] | FAIL |
| TOTAL_8.5 | native | 2,430 | 0.515 / 0.488 | 0.6861 | -0.0057 [-0.0114, -0.0002] | 2,429 | 0.517 / 0.492 | 0.6884 | -0.0004 [-0.0056, +0.0047] | FAIL |
| TT_4.5 | native | 4,860 | 0.448 / 0.418 | 0.6714 | -0.0005 [-0.0038, +0.0027] | 4,858 | 0.449 / 0.433 | 0.6762 | -0.0034 [-0.0063, -0.0005] | FAIL |
| F5_TOTAL_4.5 | native | 2,430 | 0.522 / 0.496 | 0.6870 | -0.0015 [-0.0079, +0.0046] | 2,429 | 0.516 / 0.502 | 0.6827 | -0.0022 [-0.0066, +0.0022] | FAIL |
| F5_ML_HOME | native | 2,044 | 0.520 / 0.540 | 0.6752 | -0.0073 [-0.0134, -0.0011] | 2,054 | 0.520 / 0.533 | 0.6806 | -0.0072 [-0.0124, -0.0015] | PASS |
| NRFI | native | 2,430 | 0.492 / 0.498 | 0.6923 | +0.0011 [-0.0024, +0.0045] | 2,429 | 0.496 / 0.494 | 0.6888 | -0.0011 [-0.0039, +0.0016] | FAIL |
| PITCHER_K_5.5 | k1 | 4,860 | 0.356 / 0.359 | 0.5801 | -0.0178 [-0.0234, -0.0122] | 4,858 | 0.358 / 0.350 | 0.5637 | -0.0245 [-0.0301, -0.0186] | PASS |
| PITCHER_OUTS_17.5 | freq | 4,860 | 0.389 / 0.384 | 0.6179 | -0.0249 [-0.0311, -0.0188] | 4,858 | 0.364 / 0.363 | 0.5953 | -0.0314 [-0.0362, -0.0267] | PASS |
| PITCHER_HITS_4.5 | freq | 4,860 | 0.567 / 0.550 | 0.6635 | -0.0153 [-0.0217, -0.0085] | 4,858 | 0.530 / 0.529 | 0.6501 | -0.0259 [-0.0325, -0.0186] | PASS |
| PITCHER_ER_2.5 | freq | 4,860 | 0.444 / 0.420 | 0.6668 | -0.0098 [-0.0157, -0.0041] | 4,858 | 0.426 / 0.407 | 0.6580 | -0.0132 [-0.0191, -0.0072] | PASS |
| PITCHER_BB_1.5 | freq | 4,860 | 0.510 / 0.517 | 0.6678 | -0.0109 [-0.0166, -0.0047] | 4,858 | 0.530 / 0.542 | 0.6563 | -0.0182 [-0.0242, -0.0121] | PASS |
| HITS_0.5 | freq | 43,740 | 0.617 / 0.612 | 0.6596 | -0.0038 [-0.0049, -0.0026] | 43,722 | 0.610 / 0.607 | 0.6628 | -0.0042 [-0.0055, -0.0030] | PASS |
| HITS_1.5 | freq | 43,740 | 0.222 / 0.219 | 0.5170 | -0.0038 [-0.0048, -0.0027] | 43,722 | 0.217 / 0.215 | 0.5121 | -0.0031 [-0.0042, -0.0021] | PASS |
| TOTAL_BASES_1.5 | freq | 43,740 | 0.359 / 0.356 | 0.6422 | -0.0034 [-0.0044, -0.0024] | 43,722 | 0.353 / 0.350 | 0.6393 | -0.0037 [-0.0048, -0.0027] | PASS |
| HOME_RUNS_0.5 | freq | 43,740 | 0.117 / 0.117 | 0.3509 | -0.0013 [-0.0021, -0.0006] | 43,722 | 0.117 / 0.115 | 0.3476 | -0.0017 [-0.0024, -0.0010] | PASS |
| RBI_0.5 | freq | 43,740 | 0.302 / 0.298 | 0.6022 | -0.0020 [-0.0031, -0.0010] | 43,722 | 0.301 / 0.294 | 0.5998 | -0.0027 [-0.0037, -0.0017] | PASS |
| RUNS_0.5 | freq | 43,740 | 0.392 / 0.376 | 0.6529 | -0.0028 [-0.0043, -0.0014] | 43,722 | 0.392 / 0.378 | 0.6554 | -0.0030 [-0.0043, -0.0016] | PASS |
| WALKS_0.5 | freq | 43,740 | 0.291 / 0.286 | 0.5811 | -0.0034 [-0.0045, -0.0023] | 43,722 | 0.308 / 0.299 | 0.5931 | -0.0045 [-0.0058, -0.0032] | PASS |
| JOINT_HOME_WIN+OVER_8.5 | indep | 2,430 | 0.260 / 0.243 | 0.5517 | -0.0007 [-0.0017, +0.0003] | 2,429 | 0.260 / 0.254 | 0.5614 | -0.0004 [-0.0015, +0.0007] | FAIL |
| JOINT_K_OVER_5.5+WIN | indep | 4,860 | 0.211 / 0.218 | 0.4811 | -0.0035 [-0.0051, -0.0018] | 4,858 | 0.211 / 0.205 | 0.4577 | -0.0007 [-0.0024, +0.0009] | FAIL |
| JOINT_OUTS_OVER_17.5+WIN | indep | 4,860 | 0.251 / 0.247 | 0.5289 | -0.0067 [-0.0102, -0.0031] | 4,858 | 0.236 / 0.235 | 0.5083 | -0.0070 [-0.0101, -0.0038] | PASS |
| JOINT_HIT+RUN | indep | 43,740 | 0.341 / 0.330 | 0.6245 | -0.0189 [-0.0216, -0.0163] | 43,722 | 0.338 / 0.328 | 0.6258 | -0.0197 [-0.0230, -0.0166] | PASS |
| JOINT_RUN+WIN | indep | 43,740 | 0.257 / 0.251 | 0.5552 | -0.0088 [-0.0103, -0.0074] | 43,722 | 0.257 / 0.252 | 0.5564 | -0.0088 [-0.0102, -0.0073] | PASS |
| JOINT_TB_OVER_1.5+TT_OVER_4.5 | indep | 43,740 | 0.213 / 0.203 | 0.4970 | -0.0056 [-0.0082, -0.0031] | 43,722 | 0.211 / 0.205 | 0.4999 | -0.0067 [-0.0093, -0.0043] | PASS |

## Holdout: projections (mean absolute error; projection = the simulated mean)
| projection | 2025 MAE | bias | minus baseline | 2026 MAE | bias | minus baseline |
|---|---|---|---|---|---|---|
| TEAM_RUNS | 2.510 | +0.116 | native +0.0093 [-0.0030, +0.0209]; league -0.0245 [-0.0429, -0.0068] | 2.501 | +0.102 | native -0.0031 [-0.0136, +0.0075]; league -0.0306 [-0.0471, -0.0141] |
| TOTAL | 3.604 | +0.231 | native -0.0158 [-0.0445, +0.0120]; league -0.0131 [-0.0452, +0.0191] | 3.565 | +0.205 | native +0.0093 [-0.0148, +0.0336]; league -0.0075 [-0.0392, +0.0268] |
| MARGIN | 3.493 | -0.096 | native +0.0013 [-0.0180, +0.0211]; league -0.0884 [-0.1218, -0.0540] | 3.467 | -0.075 | native -0.0297 [-0.0481, -0.0112]; league -0.0979 [-0.1298, -0.0644] |
| F5_TOTAL | 2.623 | +0.182 | native +0.0307 [+0.0045, +0.0565]; league +0.0208 [-0.0047, +0.0477] | 2.599 | +0.139 | native +0.0180 [-0.0006, +0.0374]; league -0.0051 [-0.0314, +0.0217] |
| PITCHER_K | 1.737 | -0.038 | k1 -0.0754 [-0.0915, -0.0587] | 1.721 | +0.056 | k1 -0.0982 [-0.1151, -0.0815] |
| PITCHER_OUTS | 2.757 | -0.035 | - | 2.826 | +0.099 | - |
| PITCHER_HITS | 1.696 | +0.084 | - | 1.699 | +0.036 | - |
| PITCHER_ER | 1.573 | +0.097 | - | 1.564 | +0.059 | - |
| PITCHER_BB | 1.004 | +0.013 | - | 0.993 | +0.019 | - |

F5 total error is worse than the native method in 2025 (+.031 [+.005, +.057]).

80% interval coverage, observed / the interval's own probability: team runs .843/.862 and .855/.862; total .836/.843 and .838/.843;
strikeouts .858/.872 and .863/.873; outs .876/.864 and .859/.862; earned runs .920/.921 and .921/.924 (2025, 2026).

## What each input family is worth
Plate-appearance log loss x 100,000. Cost of removing the family (positive = it helps); whole-day bootstrap 95% interval; about 183,000
plate appearances a season.

| family | 2024 (development) | 2025 holdout | 2026 holdout | verdict |
|---|---|---|---|---|
| all Statcast families together (gain) | 131.3 [106.0, 158.0] | 118.2 [93.4, 143.6] | 152.2 [123.9, 178.2] | keep |
| contact: xBA, xSLG, hard hit, barrel, fly ball | 45.9 [32.7, 59.3] | 36.3 [23.5, 49.1] | 33.2 [19.2, 46.8] | keep |
| location score | 8.6 [2.4, 14.8] | 5.3 [-1.2, 11.6] | 7.4 [-0.3, 14.4] | not proven |
| pitch mix against the batter | 8.4 [0.9, 16.6] | 0.9 [-5.0, 6.5] | 8.6 [3.2, 13.9] | helps in one holdout year |
| fastball velocity and its trend | 35.3 [21.8, 49.1] | 36.8 [23.8, 51.0] | 62.5 [49.0, 75.0] | keep |
| whiffs, called strikes, chases | 21.2 [10.3, 32.0] | 15.6 [6.2, 25.5] | 13.6 [3.4, 23.5] | keep |
| umpire | 7.2 [2.7, 11.5] | 3.5 [-0.8, 7.6] | 2.7 [-1.9, 7.1] | not proven |
| catcher | 6.9 [3.4, 10.6] | 7.3 [2.7, 11.5] | 7.5 [3.1, 11.9] | keep |
| defence | 5.2 [1.1, 9.3] | 4.0 [-0.7, 8.7] | 5.7 [1.5, 10.1] | helps in one holdout year |
| park | 65.5 [50.3, 81.6] | 65.1 [51.5, 79.3] | 66.7 [51.3, 81.9] | keep |
| platoon | 112.3 [89.1, 135.9] | 128.9 [103.4, 152.5] | 148.8 [124.9, 173.8] | keep |
| home | 10.1 [3.3, 17.1] | 11.8 [4.9, 18.6] | 10.8 [3.4, 18.3] | keep |
| times through order | 52.1 [35.6, 69.8] | 48.7 [33.2, 64.5] | 62.1 [45.2, 77.9] | keep |
| own pitch-quality score, ADDED to the rest (gain) | 1.7 [-1.6, 4.9] | 1.4 [-2.0, 5.1] | 2.0 [-1.2, 5.1] | left out: adds nothing |

Umpire and location were kept on 2024 evidence; neither holdout interval excludes zero, so treat them as unproven.

## Against DraftKings: props, Sep 15-27 2026 (inside the 2026 holdout)
Last two-sided pre-game quote (often about two hours old), multiplicative no-vig; 3,886 quotes matched, 159 not (player not in the
starting nine, or no single matching game). Whole-game bootstrap. Prices are private; aggregates only.

| market | n | games | model said / happened | log loss model / DK | difference | flat bets when model EV > 0 |
|---|---|---|---|---|---|---|
| hits | 2,910 | 165 | .582 / .574 | .6675 / .6666 | +.0009 [-.0021, +.0039] | 1,047, ROI -2.8% [-8.1, +2.8] |
| total bases | 678 | 94 | .409 / .419 | .6820 / .6779 | +.0042 [-.0018, +.0103] | 217, ROI -8.3% [-22.1, +6.2] |
| strikeouts | 298 | 162 | .527 / .487 | .7107 / .6856 | +.0251 [+.0028, +.0501] | 199, ROI -0.2% [-11.8, +12.0] |

The audit of the older models on nearly the same quotes gave: strikeouts K1 +.051, native +.091; hits H2 +.003, native +.014; total bases native +.014. Our
lineups are the ones that actually played, which helps the model on quotes taken before lineups were posted.
NO_DATA against DraftKings: every game line, F5, NRFI, outs, hits allowed, earned runs, walks, runs, RBI.

## What would settle it
Two-sided DraftKings quotes with a capture time after lineups are posted and before first pitch, for:
1. all 2,430 regular-season games of 2026 (or 2025): moneyline, run line, total, team totals, F5 moneyline and total, NRFI. One season
   gives an interval of about +/-.004 log loss on the moneyline.
2. starter strikeouts for about 1,700 starts (+/-.010) or 6,700 (+/-.005); the 298 here give +/-.024. Outs, hits allowed, earned runs and walks for
   the same starts.
3. hits, total bases, home runs, RBI, runs: 60 or more full slates (total bases need about 2,700 quotes for +/-.003).
Otherwise: capture the same from opening day 2027 and score prospectively.

## Limits
Weather, wind, roof, injuries, pitch limits and late scratches are not inputs (no free source reachable). Bench players are one league-average
pinch hitter. Steals are league-average, not by runner, so stolen-base props are NO_MODEL. Relievers have no lines of their own.
The native baseline here is its method on point-in-time inputs, not its hand-exported inputs, which have no history.
Savant's expected values per batted ball are read as published today and may have been revised slightly since the day of the game.

## Board runner proof, 2026-09-20 (one day, a check of the plumbing and not new evidence)

State through 2026-09-19. Lineups are the ones actually used, so this is a REPLAY with lineup hindsight and the draws say so.
399 private DraftKings prop rows in 15 games: 362 priced, 37 NO_MODEL, 0 NO_PRICE. The 37: 26 in a game the quotes start 125
minutes after the schedule file does (refused, limit 90), 9 on players who did not start, 2 where the names differ (Leonardo / Leo).
724 forecasts logged; graded from the one free feed all 724 are HELD:SECOND_SOURCE_MISSING, so the report is NO_DATA. That feed
alone settles all 362 lines the same way as the quote supplier. Against the saved holdout rows: 362 of 364 matched (the other 2 are
the name case), results agree on all, probabilities differ by at most 0.032 (SD 0.012, the size simulation error gives between the two draw counts).
At equal draws and seed all 23 saved tables of the day's 15 games are reproduced exactly.
