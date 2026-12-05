# Preregistration — PropLine fresh holdout and challenger P1R-C (pregame role). PAPER / 0u / NON_COUNTED.

Committed before any PropLine outcome is read. Research only; no frozen model or production file changes.
Owner direction: #57, Dec 5 2026 (60/25/15 split; "Did we get more accurate?"). Adoption is NOT requested:
it still needs the owner's per-item go and must beat BOTH the current model and the market out of sample.

## Data (fresh; never used to build or tune P1R, P1R-B or P1R-C)
PropLine `graded-player-props-sample`, file `nfl_graded_props_14d.csv.gz`, CC BY 4.0, attribution PropLine.
SHA-256 053f6a5ef9b68ee4eb9f4f9bb71fe6daf9e3759d092c414bd1df28ea0b2a7b5c (matches the publisher's listing;
held in the owner's Drive, file 1K49Q_7Fg-aGpiMCdgsSGKEowjBO1uNj4; not committed). Prices are PropLine's record
of DraftKings: an aggregator, NOT an original DraftKings source chain.

## Cohort (fixed, outcome-free; `propline_holdout.py cohort`)
DraftKings Over/Under rows of receptions, receiving, rushing and passing yards. One pair per event, player and
market: equal `closing_point`, both `closing_price`s present, identical `closing_at`, before `commence_time`.
Pairs with no synchronized close, more than one close, unmapped ESPN player ID or no nflverse schedule match are
excluded and counted. Outcome columns are dropped on read. Run before this file was committed:
1,016 pairs, 32 events, NFL 2026 weeks 2-3 (receptions 377, receiving yards 387, rushing 187, passing 65);
excluded: 12 unmatched player IDs, 9 unsynchronized, 2 ambiguous. Market P(over): POWER_V1 (frozen v5 devig_power).

## Settlement (independent of PropLine)
Result = nflverse weekly stats for that player and week. Rows with no nflverse row are NO_INDEPENDENT_RESULT; rows
where PropLine's `actual_value` differs from nflverse by more than 0.5 are RESULT_CONFLICT; PropLine voids and
exact landings are excluded. All are counted. Agreement with PropLine's own result is reported.

## Models (frozen here)
- P1R: `p1_reconstructed.py` at 203f6d34 logic (table refit 2018-22).
- P1R-B: `p1r_b.py` (receptions bin split, prereg cf7b2fc4).
- P1R-C: `p1r_c.py`. P1R-B plus snap share of PRIOR games from nflverse `snap_counts`:
  (1) pct = the real offense_pct; (2) history uses only games with pct >= 0.5 for every position;
  (3) the table is refit on 2018-22 player-games whose mean pct over the 3 prior games was >= 0.5,
  per bin where that bin has >= 200 such rows, otherwise P1R-B's bin. On 2018-22 training data only, before
  this file was committed: role-eligible pairs 14,799 (skill) / 2,521 (QB); bins refit: receptions 8 of 9
  (not 0.5-1.0), receiving yards 4 of 4, rushing 3 of 4, passing yards 2 of 2, others as P1R-B.
  A scored row that is not role-eligible, or that P1R-C cannot price, keeps P1R-B's probability (ROLE_FALLBACK,
  counted), so every model is scored on the same rows. No injury-report input (not in this hypothesis).
Scored rows = cohort rows that P1R prices and that settle. The set depends on P1R only, never on a challenger.
Rows are joined by identity key (event, ESPN player, market, closing point, close time), unique, never by position.

## Test (k = 4, alpha = 0.05 / 4 = 0.0125 each; event-clustered bootstrap by PropLine event_id, seed 20261205,
2,000 reps; >= 5 blocks or withheld; >= 30 blocks = confirmatory, otherwise exploratory)
- C1: Brier(P1R-B) - Brier(P1R) < 0 (does the bin fix replicate on fresh data?)
- C2: Brier(P1R-B) - Brier(DK) < 0
- C3: Brier(P1R-C) - Brier(P1R-B) < 0 (does the role rule help?)
- C4: Brier(P1R-C) - Brier(DK) < 0
Pass = the upper end of the 98.75% interval is below 0. Secondary, descriptive only: log loss, by-market Brier,
mean priced P(over) vs over rate, calibration by decile, the census.

## Development cohort (not a holdout)
The 358-row Nov 29 + Dec 3 benchmark was examined while building P1R-B; P1R-C numbers on it are reported as
development/regression only, clustered by game label, 11 games, EXPLORATORY.

## What would count as a result
C3 and C4 decide whether the role rule improved accuracy and whether anything beat DraftKings on fresh data.
A C4 fail means no edge over DraftKings, whatever C3 says. A pass is still not a validated play, nor adoption.
