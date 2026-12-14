# Multi-season CFB ratings audit

Combine exact normalized SportsDataverse season batches with
`cfb_ratings_audit.combine`. It checks payload hashes and refuses
duplicate canonical IDs, mismatched seasons, and unbound payloads.
Keep the original release and observation receipts. Run the existing
chronology-checked training engine, then call `audit` with the identical
snapshot. The audit checks the event/roster counts and fits, records
counts by season, connected components, per-team game and opponent
coverage, offense and defense distributions, and robust outlier flags.
Opponent strength is mean opponent net rating (offense plus defensive
strength) across admitted games; it is a diagnostic from the same fit,
not an independent strength-of-schedule measure.

The 2023–25 archive check used SportsDataverse (sportsdataverse.org;
CC BY 4.0 for publisher contributions), exact published asset digests
and season-specific FBS affiliation. It admitted 792, 798 and 808
games respectively, with 136 teams in one connected component.
The archive was first retained Dec 14, 2026; it cannot qualify for
past fit cutoffs.

The legacy 45-day half-life heavily shrinks a fit made this long after
the sample; even the newest game has weight under 0.01. The pooled
net point ratings consequently span less than half a point. Do not use
them as current team-strength priors or interpret an outlier flag as a
forecast. Replacing the weighting requires a separately declared,
tested challenger, not backdating an observation or weakening the
gate. Obtain newer verified results and/or predefine a season-aware
weighting candidate, then evaluate on untouched future games. No
accuracy claim, price, card, or change to the frozen engine.
