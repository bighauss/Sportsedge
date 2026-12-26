# NFL-RYO1: Receiving Yards Overs, PAPER/0u forward challenger

This test fills the NFL forward slot left open when the recency-allocation challenger was retired on 2026-12-26.

It is **paper only at 0u**. It is not a card, not a validated edge, and is never staked. It is tracked separately from validated results.

This file and `card.py` are frozen by the commit that adds them. That commit lands before the first forward slate, CIN@IND, kickoff 2026-12-26T21:30Z (Saturday). Any change after that is a new, separate preregistration made before new data. No other shift value may be substituted once forward results exist.

## Basis (in-sample, disclosed)
The Dec 26 line replay (`research/line_replay/RESULTS.md`) found that DK Receiving Yards Overs hit **+0.060 [+0.012, +0.104]** more often than the multiplicative no-vig P. That came from n 498 rows in 42 games, Weeks 12–15.

That observation is in-sample. The same weeks were examined by earlier prop lanes, and the replay's own hold-out went 0-for-12 on its challengers. This test does not claim the effect; it measures it forward.

## Rule (`card.py`, frozen)
- **Eligible rows:** DK two-sided full-game Receiving Yards props. Each is the last snapshot captured before kickoff, with an overround between 1.00 and 1.15. Officially inactive players are excluded.
- **Probability:** p = DK no-vig P(Over) + **0.03**. This shift is committed once. It is half the in-sample estimate, a shrinkage choice, not a validated value.
- **Expected value:** EV = p × decimal(Over price) − 1.
- **Paper selections:** EV ≥ 0.02, one per player, the top 3 per slate. Stake is 0u.
- **Output:** every eligible row is written out per slate, not only the selections.

## Forward scoring
| Item | Rule |
|---|---|
| Outcome | Receiving yards from nflverse player stats, confirmed by a second box-score source (two-source grading). Otherwise the row is held. Pushes are void. |
| Primary measure | Over-frequency gap = observed Over rate − mean DK no-vig P(Over), over **all** eligible rows. Reported with a game-clustered bootstrap 95% CI, 10,000 resamples: games drawn with replacement using `numpy.random.default_rng(20261226)`, percentile interval. The log-loss CI uses the same seed and resamples. |
| Secondary measures | Log loss of p vs DK no-vig over all eligible rows; the paper selections' win/loss and units at the DK price (descriptive only). |
| Sample | Scored once at **n = 300 eligible rows**, or at the end of Week 18 if that comes first. If fewer than 150 rows exist at the end of Week 18, the result is INSUFFICIENT_N, not a pass. |
| Pass | CI lower bound > 0 **and** the log-loss gap's upper CI < 0. |
| Retire | Retired if the upper CI of the gap is < +0.03 (the committed shift is not supported), or on any FAIL. |

## Amendment log
- 2026-12-26, before the first forward slate: the bootstrap seed was stated (owner requirement). No rule, threshold or sample size changed.

## Power (feasibility)
Each NFL Sunday captures roughly 60–100 two-sided Receiving Yards rows, so n = 300 takes about 3–5 full-slate captures.

At n = 300 in about 30 games, with per-row SD of the over indicator about 0.5 and a cluster design effect of about 1.5, the CI half-width is about 1.96 × 0.5 × √(1.5/300) ≈ 0.069.

That is enough to reject a gap of 0. It is **not** enough to separate +0.03 from +0.06. A pass here earns a further forward test, not a card.
