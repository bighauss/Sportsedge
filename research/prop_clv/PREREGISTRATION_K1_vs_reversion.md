# Preregistration — does K1 add open-to-close information beyond mean reversion? PAPER / 0u / NON_COUNTED.

Committed before any statistic below is computed. Supersedes the interpretation of CLV-M (933b0151 / ff136dca),
which owner review (#57 c7445560251) showed a constant 50% control can match: the open-to-close move may be
ordinary reversion of opening prices, not model information. K1 is NOT validated and stays research-only.

## Cohort: immutable, quotes only (built before any model is priced)
All PropLine DraftKings `pitcher_strikeouts` Over/Under pairs (both files; SHAs in PREREGISTRATION.md) with:
equal `opening_point` and `closing_point` on both sides; all four prices present; one shared `opening_at` and one
shared `closing_at`; opening_at < closing_at < commence_time; MLBAM player ID; exactly one such pair per event and
pitcher. No outcome column (`resolution`, `actual_value`, scores) is read to build or filter it. Line moves
(opening_point != closing_point) and other exclusions are reported as census. Voids/DNP are NOT excluded (a price
move exists either way); their count is reported after the test, read only for the census.

## K1 as known at the opening (identity and availability)
- Pitcher = the DK-listed pitcher (the probable starter as of the opening), not the actual starter after the game.
- His team = the team he pitched for in his most recent appearance in the state; opponent = the other team of the
  PropLine event (full names mapped to Statcast codes). Unmappable rows are counted, not dropped silently.
- Availability: Statcast carries game dates, not final times, and the MLB Stats API is not reachable here, so actual
  final timestamps are unavailable. Conservative rule: a game on US-Eastern date X counts as known only from
  (X + 1 day) 10:00 UTC. The state for a row holds only such games known strictly before its `opening_at`.
- K1 code: unchanged (#652, git blob e08879a8); only the state cutoff and identity inputs above differ.

## Controls (fixed; each makes a probability from the opening price alone)
- N50: p = 0.5.
- SHR: p = 0.5 + 0.5 * (p_open - 0.5) (opening shrunk halfway to 0.5).

## Statistics (all on the identical cohort; p_open, p_close = POWER_V1 no-vig, frozen v5)
move = p_close - p_open; r = 0.5 - p_open (reversion direction); k = p_K1 - p_open.
PRIMARY (k = 1, alpha = 0.05): OLS move = a + b_rev * r + b_k1 * k over the whole cohort. Pass iff the
event-clustered bootstrap 95% interval for b_k1 (2,000 reps, seed 20261205) lies entirely above 0.
Sensitivity (reported, not a second test): the same interval with bootstrap blocks = US-Eastern game date
(13 blocks; labelled EXPLORATORY < 30).
Secondary, descriptive, identical rows: for K1, N50 and SHR, rows with |p - p_open| >= 0.05, mean signed move and
share positive; the paired mean of (K1 signed move - N50 signed move) on rows where both act; and the
DISAGREEMENT subset, rows where K1's direction is opposite to the reversion direction and |k| >= 0.05, mean move
toward K1 (if K1 carries its own information this should be > 0; reversion alone predicts < 0).

## Reading
b_k1 > 0 with the interval above 0 = K1 carries open-to-close information beyond reversion (still not profit, not
a validated play, not adoption; forward capture needed). Otherwise K1's earlier CLV-M is attributed to reversion.
NFL CLV-N stays "inconclusive / not validated at the open" (not re-run point-in-time), per owner review.
