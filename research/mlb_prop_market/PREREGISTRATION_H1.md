# Preregistration — H1, MLB batter hits vs DraftKings. PAPER / 0u / NON_COUNTED.

Committed before any H1 probability is computed and before any outcome is read. Research only; no frozen model is
touched, nothing is promoted. Code: `h1_hits.py` (this commit). Constants below are fixed here and are NOT fitted
on the test window.

## Independence caveat (owner review #57 c7445560251)
Batter hits is a new market hypothesis, but on the SAME PropLine dates and events as K1 (pitcher strikeouts).
It is not a wholly independent sample, and any result is one more test on the same window. It is benchmarked
against the market and a neutral baseline, not against K1.

## Cohort (built quotes-only; outcome columns `home_score`, `away_score`, `resolution`, `actual_value`,
`resolved_at` are dropped on read)
PropLine DK `batter_hits` Over/Under (both MLB files; SHAs in PREREGISTRATION.md). Exactly one Over and one Under
per (event, player); MLBAM player ID; same `closing_point` both sides; both closing prices; one shared `closing_at`
before `commence_time`. Census already computed from quotes only:
CLOSE_COHORT 3,631 pairs / 175 events (line 0.5: 3,398; 1.5: 233); NO_MLBAM_ID 30; NOT_SYNCHRONIZED 5.
Open-close subset: opening_point = closing_point on both sides, both opening prices, shared `opening_at` before
the close: 3,315 pairs / 174 events (line moved 107; opening unusable 209; reported, not imputed).

## H1 (fixed)
p_hit = current-season H/PA shrunk to a prior with 200 PA; prior = previous-season H/PA shrunk to the league rate
with 300 PA (league rate from all known PA). E[PA] = (PA in last 20 games + 3 x 4.1) / (n + 3). PA ~ discretized
Normal(E[PA], 0.8) on 1..6; hits | PA ~ Binomial(PA, p_hit). No opponent, park, lineup-slot or handedness terms.
State: Statcast regular-season PA (2023-2026). Close test: games on ET dates before the game date. Open test:
games known strictly before `opening_at` under the K1 rule (ET date X known from X+1 10:00 UTC).

## Settlement (independent of PropLine)
Statcast hits for the batter on that ET date: exactly one game required (none -> DNP census; two -> doubleheader
census). PropLine `actual_value` is read only afterwards as a cross-check; a disagreement over 0.5 is excluded and
counted. PropLine voids/pushes are counted, not scored.

## Tests (k = 2, alpha = 0.025 each; event-clustered bootstrap, 2,000 reps, seed 20261205)
- A1 accuracy: Brier(H1) - Brier(DK close no-vig, POWER_V1 frozen v5). PASS iff the 97.5% interval < 0.
- A2 open-to-close beyond reversion: OLS move = a + b_rev (0.5 - p_open) + b_h1 (p_H1 - p_open) on the open-close
  subset. PASS iff the interval for b_h1 > 0.
Descriptive, identical rows: log loss; means vs over rate; by line; H1 and N50 (p = 0.5) signed moves at
|p - p_open| >= 0.05; the disagreement subset (H1 opposite to reversion).

## Reading
A1 fail = H1 less accurate than the DK close (the expected outcome for a model without lineup/opponent inputs).
An A2 pass is a candidate signal only: not profit, not validated, not adoption; forward capture would be needed.

## Amendment A1-PIT (Dec 5 2026, after the first result a54758af; owner audit #57)
The close test's state cutoff ("ET dates before the game date") could include games not yet known under the
conservative availability rule at `closing_at` (owner count: 168 of 3,631 close quotes). Correction, the only change:
the close-test state holds games known strictly before `closing_at` under the same rule as the open test (ET date X
known from X+1 10:00 UTC), capped at the day before the game. Model constants, cohort, settlement, tests and alpha are
unchanged. This is a correction made AFTER outcomes were seen, so the rerun is a PIT-clean restatement of A1, not a
fresh confirmatory test. Settlement reporting also corrected: agreement is 3,099 of 3,107 comparable rows (99.74%);
the 8 conflicts are excluded, not counted as agreements.
