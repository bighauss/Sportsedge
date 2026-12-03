# MA1 — MLB props anchored on the DraftKings line (PRE-REGISTRATION)

Written and pushed Dec 2 2026 (CT) before any MA1 number exists. PAPER / 0u / NON_COUNTED. Research only.

## Why
MK1 (slice 2): K1 and HB1 used as standalone prices lose to DK no-vig in every market. MA1 starts from the DK price
and lets the projection move it only as far as past data say it should.

## Data and window
PropLine 14-day graded props (CC BY 4.0, raw not committed), DraftKings, markets pitcher_strikeouts, batter_hits,
batter_total_bases. Closing pairs: last over and under, same line, close_trust verified_pregame_timestamp. Join exactly
as MK1 v1 (Chadwick exact normalized name + US/Eastern commence date; 0 or >1 candidate = unmatched or ambiguous).
Projections: K1 and HB1 window pmfs (Sep 14-27 2026) from slices 1-2, unchanged (HB1 pmf as recorded, pitcher term
included). Valid window: Sep 15-27 2026 only. No earlier timestamped DraftKings MLB prop data exists in the registry
(odds-registry coverage); none is used.

## Model (fixed before results)
p_dk = multiplicative no-vig P(over). z = logit(p_model) - logit(p_dk), p_model clipped to [0.01, 0.99].
p_MA1 = sigmoid(logit(p_dk) + beta_m * z), one beta per market m.
Walk-forward by commence date (US/Eastern): beta_m for day d is fitted only on pairs from days < d by maximizing the
Bernoulli log likelihood minus 10 * beta^2 (ridge toward 0 = pure DK). If fewer than 50 prior pairs for market m,
beta_m = 0 (p_MA1 = p_dk). Fit: Newton iterations, |beta| capped at 2.

## Metrics and criteria
Log loss of MA1 vs DK no-vig on all pairs (beta=0 days contribute zero difference), per market and pooled; day-block
bootstrap 2,000 reps, seed 20261203. Flat 1u paper bets at the DK price where p_MA1 - p_dk >= 0.03 (over) or
<= -0.03 (under). The beta path is reported.
PASS only if pooled MA1 - DK log-loss CI is entirely < 0 AND n_bets >= 100 with ROI CI lower bound > 0.
Expected to be underpowered (about 12 test days); a null is reported as a null.
Same model on opening quotes is reported as a secondary, not a criterion.
