# Experimental card: NFL Receiving Yards Overs (EXPERIMENTAL — UNPROVEN)

Owner go: 2026-12-26 ("Merge and experimental", then "Over"). This is **not** a validated edge, and it is tracked separately from validated results.
It is frozen by this commit, before any forward slate. Any later change is a new preregistration made before new data.

## Basis
The Dec 26 line replay (`research/line_replay/RESULTS.md`) found that DK Receiving Yards Overs hit
+0.060 [+0.012, +0.104] more often than the multiplicative no-vig P (n 498, 42 games, Weeks 12–15).

This is a single in-sample, after-the-fact observation. The same weeks were also examined by earlier prop lanes.

## Rule (`card.py`, frozen)

| Parameter | Setting |
|---|---|
| Rows eligible | DK two-sided full-game Receiving Yards props only, last snapshot captured before kickoff |
| Overround window | 1.00–1.15 |
| Probability | p = DK no-vig P(Over) + 0.03 (half the observed effect, as shrinkage) |
| EV | EV = p × decimal(Over) − 1 |
| Play threshold | keep EV ≥ 0.02 |
| Selection | one play per player; the top 3 by EV per slate |
| Stake | 0.25u each |

At typical −115/−115 pricing the rule produces no play: EV is about −0.9%. It fires only where the Over is cheap relative to the Under.

## Forward scoring
- **Unit:** every slate's card is graded against nflverse box-score receiving yards.
- **Pushes and voids:** a push is void, and a void scores nothing.
- **Reporting:**
  - win/loss and units at the actual DK price;
  - log loss of card p against DK no-vig p, over **every** eligible row (not just the plays), so that the rule is judged on its whole denominator;
  - the original observation re-measured forward: observed Over frequency minus DK no-vig, with a game-clustered 95% CI.
- **Stop:** at the Week 18 end, or at 300 eligible rows.
- **Retire the rule** if the forward effect's upper CI is below +0.03.
