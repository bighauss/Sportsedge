# SYNTHETIC results of the PGA engine proof (Dec 26, 2026). PAPER / 0u

Made-up golf only. These numbers say that the code recovers a truth we wrote ourselves. They say nothing
about real golf, about calibration on real events, or about any edge against DraftKings.

Rules: `PREREG_synthetic.md`. 45 history events, 5 tuning events, 30 scored events per source.

| Run | Code | holes source | normal source |
|---|---|---|---|
| 1. seed 20261226 | as first written | pass, but skill error 1.197 against a limit of 1.20 | pass |
| 2. seed 20261226 again | wave variance fixed | **FAIL rule 1**: skill error 1.497 | pass |
| 3. seed 20261227, new, scored once (Amendment 1) | wave fix, `form_sd = 0` removed | pass | pass |

"Skill error" is the SD of (estimated - true skill) / stated uncertainty; 1 is right, more is overconfident.
Run 1 was repeated and came back byte for byte. Run 1's pass was luck: on four other seeds of each source the no-form
setting averaged 1.18, 1.36 and 1.53 for half-lives 180, 365 and 730, against 0.93, 0.98 and 1.03 with it.

## Run 3

Recovery:

| Source | Tuned (half-life / form / course) | corr | skill error | round SD, true | week SD (0.6) | common SD (0.8) | wave SD (0.5) |
|---|---|---|---|---|---|---|---|
| holes | 180 / 0.35 / 0.0 | 0.897 | 0.898 | 2.82, 2.80 | 0.68 | 0.80 | 0.45 |
| normal | 730 / 0.35 / 0.25 | 0.875 | 1.042 | 2.82, 2.80 | 0.66 | 0.85 | 0.47 |

Log loss, and the difference from each baseline with its event-bootstrap 95% interval (negative is better):

| Source | Market | Rows | Log loss | Mean p / y | Slope | vs equal golfers | vs raw average | vs oracle |
|---|---|---|---|---|---|---|---|---|
| holes | MAKE_CUT | 3600 | 0.6396 | 0.583 / 0.574 | 1.02 | -0.0428 [-0.0513, -0.0347] | -0.0030 [-0.0061, +0.0002] | +0.0170 [+0.0101, +0.0237] |
| holes | MATCHUP | 1730 | 0.6411 | 0.501 / 0.506 | 0.98 | -0.0522 [-0.0652, -0.0384] | -0.0029 [-0.0074, +0.0017] | +0.0235 [+0.0136, +0.0341] |
| holes | R1_SCORE_OVER | 3600 | 0.6644 | 0.462 / 0.439 | 0.95 | -0.0292 [-0.0405, -0.0188] | -0.0125 [-0.0213, -0.0034] | +0.0125 [+0.0072, +0.0174] |
| holes | TOP_20 | 3600 | 0.3961 | 0.167 / 0.167 | 1.10 | -0.0556 [-0.0630, -0.0489] | -0.0023 [-0.0051, +0.0004] | +0.0240 [+0.0170, +0.0308] |
| holes | TOP_20_INC_TIES | 3600 | 0.4214 | 0.184 / 0.185 | 1.10 | -0.0581 [-0.0657, -0.0513] | -0.0027 [-0.0055, +0.0003] | +0.0258 [+0.0181, +0.0337] |
| normal | MAKE_CUT | 3600 | 0.6377 | 0.584 / 0.586 | 1.01 | -0.0412 [-0.0496, -0.0330] | -0.0013 [-0.0029, +0.0002] | +0.0161 [+0.0117, +0.0208] |
| normal | MATCHUP | 1733 | 0.6410 | 0.503 / 0.485 | 0.97 | -0.0530 [-0.0672, -0.0385] | -0.0027 [-0.0057, -0.0001] | +0.0268 [+0.0152, +0.0391] |
| normal | R1_SCORE_OVER | 3600 | 0.6549 | 0.451 / 0.452 | 1.19 | -0.0350 [-0.0454, -0.0247] | -0.0062 [-0.0164, +0.0045] | +0.0109 [+0.0058, +0.0159] |
| normal | TOP_20 | 3600 | 0.4032 | 0.167 / 0.167 | 1.00 | -0.0474 [-0.0579, -0.0373] | -0.0033 [-0.0050, -0.0018] | +0.0220 [+0.0152, +0.0291] |
| normal | TOP_20_INC_TIES | 3600 | 0.4264 | 0.184 / 0.184 | 1.03 | -0.0516 [-0.0622, -0.0417] | -0.0036 [-0.0053, -0.0020] | +0.0208 [+0.0143, +0.0277] |

## Read with care

- The gain over a plain shrunk average is small (0.001 to 0.004 in log loss for make cut, top 20 and matchups),
  and 5 of its 8 intervals include zero. The estimator has not been shown to be worth its extra parts.
- The skill SD, drift, wave and week sizes in the synthetic seasons are our assumptions. Real golf may differ.
- No withdrawal was simulated in these runs, and hole outcome shares are the assumed ones in both the
  generator (`holes`) and the engine.
- Tuning has five events, so the chosen half-life moves with small changes.

## Board runner proof on MADE-UP golf (seed 61, plumbing only, not evidence about real golf)

`adapter.py` + `golf_board.py` through `tools/run_sim_board.py`: 120 made-up golfers, 1,130 rows, 1,010 priced, 120 NO_PRICE (all
"(Inc. Ties)" rows, which the settlement modules do not cover), 1,240 forecasts logged. With one made-up origin nothing settles; with
two, 1,160 settle and 80 birdies forecasts stay HELD because the grader has no birdies market. The normal report leaves all 1,240 out.
Make-cut, top-20 and winner chances add up to 70.0, 20 and 1 (true skills: 70.3, 20, 1).
Entering a withdrawal chance of 0.5% a round refuses 260 more rows (make/miss cut pairs, three-balls, round scores and birdies):
the rules do not decide them after a withdrawal and the runner allows no undecided draw. Setting that chance to 0 prices them as if
nobody withdraws. How many undecided draws to accept is the owner's call.
