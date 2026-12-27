# PREREG: unified NFL game draw (U2 challenger). PAPER / 0u

Written before any 2025 or 2026 game was simulated by this engine and before any DraftKings row was scored with it.
The model, `params.json` and the scoring code are the ones in the commit that adds this file.

**What.** One Monte Carlo per game (`game.py`) that replays whole past drives, anchored on the frozen R2 projection.
Team points by period, quarterback, rushing, receiving, touchdown (any, 2+, first, last, by half), longest play,
kicking, sack, tackle and interception columns come from the same draws.

**Split.** Everything was tuned on 2019-2024 regular-season games. Holdout: every 2025 regular-season game and every
2026 game final in the nflverse files on disk (Weeks 1 to 16, 499 games). Weekly refit on games before the week's
first kickoff date. 4,000 draws per game, base seed 20261226. Scored once.

**Who is scored.** Players the projection rates above the floors in `run_eval.MIN`, from rosters and injury reports
only; game-day inactives are not used. A player with no snap is void. The schedule's starting quarterback is used.

**Primary test per player market (26 stats).** Log loss of P(over the naive line) against a naive baseline: the
player's own last 16 games shrunk to the base rate, both constants chosen on 2021-2024. The naive line is
floor(mean of his last 8 games) + 0.5, or a fixed line for rare events (`run_eval.FIXED_LINE`).
*Pass: whole 95% game-clustered bootstrap interval below 0 and Holm-adjusted p < .05 across the 26.*

**Game periods.** CRPS of margin and total for FG, 1H, 2H and 1Q-4Q against the pooled 2019-2024 distribution.
*Pass: 95% interval below 0.* Structure checks (overtime rate, quarter shares, ties): *pass: actual within two
binomial or sampling standard errors of the simulated value.* Consensus lines in games.csv are reported beside the
model; they are not DraftKings.

**DraftKings.** Private pregame captures of 2026 Weeks 12 to 16: last two-sided quote before kickoff, proportional
no-vig, log-loss difference with a game-clustered interval, by market and period. *Pass for a market: at least 200
rows and 30 games and the whole interval below 0.* Prior expectation: no market passes.

**Same-game pairs.** Twelve two-leg combinations at the simulated medians. *Pass: the simulated correlation lies in the
95% bootstrap interval of the realised one, and joint log loss beats the independence product (interval below 0).*

**Ablations on the holdout (reported, not used to change anything).** (1) Drive tendencies off (`vol_scale` 0).
(2) CPOE, pressure, fourth-down and tempo rates as extra inputs (`ablate_inputs.py`). On 2022-2024 none of the 28
tests survived Holm (best: CPOE on dropbacks, -0.9% squared error, unadjusted p .03), so none is in the engine.

**After this.** No parameter changes on these seasons. Any later change is a new version with a new forward test.
Nothing here is a claim of an edge. No stake, card, or risk change follows from a pass.
