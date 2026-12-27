# Preregistration: PGA engine proof on SYNTHETIC seasons. PAPER / 0u

Written and committed before the runs below. Synthetic golf only: a pass shows that the code recovers a
known truth and that its probabilities are calibrated when its assumptions hold. It says **nothing** about
real golf, real calibration or any betting edge.

**Data.** `synthetic.seasons(seed=20261226)`, 90 weekly events, 300 golfers, 120-man fields, top 65 and
ties. Two sources: `holes` (this engine made the scores) and `normal` (rounded, right-skewed normal scores
the engine did not make, so the hole model is misspecified).

**Split.** Events 1-45 are history only; events 46-60 (every third) choose half-life, form and course
settings from `validate.GRID` by mean make-cut and matchup log loss; events 61-90 are scored once.
Every fit uses only events that ended before the scored one started.

**Command.** `python -m research.pga_hole_sim.validate --synthetic {normal,holes} --out DIR` (n = 2000 draws).

**Pass rule, each source separately (all must hold):**
1. Recovery: correlation of true and estimated skill at the end >= 0.80; SD of standardised errors 0.85-1.20;
   average round SD within 5% of the truth; week SD, common SD and wave SD within 0.25 of 0.6, 0.8 and 0.5.
2. Better than equal golfers: event-bootstrap 95% interval of the log-loss difference entirely below zero for
   MAKE_CUT, TOP_20 and MATCHUP.
3. Calibration: MAKE_CUT, TOP_20_INC_TIES and MATCHUP logistic slope 0.80-1.20 and |mean p - mean y| < 0.02.
4. Near the ceiling: mean log loss within 0.03 of the oracle that knows every true skill, same three markets.

Reported without a pass rule: the raw-average baseline and the round-1 score over/under.

**Looked at before writing this:** seeds 1, 3 and 5 while building (six scored events of seed 5; skill
recovery at seed 1). No setting was changed because of them except the matchup pairing, which became random
because pairing near-equal golfers carried no information.

## Amendment 1 (Dec 26, 2026), written before its runs

Two changes after the runs above: the wave variance is taken out of `common_sd`, and `GRID` no longer offers
`form_sd = 0`. Both were found on synthetic seasons, so seed 20261226 is no longer a clean test. The changed
code is scored once per source on a **new** seed, with the same split, sizes and pass rule:
`python -m research.pga_hole_sim.validate --synthetic {normal,holes} --seed 20261227 --out DIR`.
