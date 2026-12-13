# NFL U1 inactive workload redistribution — preregistered proposal (PAPER / 0u)

Registered 2026-12-13, for games beginning Week 15. **Proposal only; no frozen
U1 code, parameters, probabilities, cards or release rules change.** The
existing teammate hold introduced by #750 stays in force until evidence passes
and the owner approves a separate implementation/promotion.

## Defect and scope

U1's `Engine.project` estimates each player's opportunities from prior own-game
shares and team volume; it has no availability-conditioned allocation. The
bridge removes confirmed inactives and holds their teammates' receiving and
passing props. Removing a row is not equivalent to redistributing opportunities.
A game-day inactive may also change play mix, efficiency and QB identity; this
proposal tests only skill-position workload, not those other effects.

Eligible markets: RB/WR/TE targets, receptions, receiving yards, carries and
rushing yards (including rush+rec yards). Red-zone target/carry allocation is
diagnostic only; no TD, QB passing, longest-play, DFS or SGP promotion under
this protocol. QB changes, ambiguous player identities, missing starter
baselines, unconfirmed statuses and projected players with no usable share
remain held. Do not treat a DNP or a late injury inferred from a box score as
a pregame inactive.

## Single candidate, fixed before evaluation

Use frozen U1 pregame opportunities and team pools, with a roster/inactive
snapshot independently timestamped before kickoff. For each eligible team and
channel (targets, carries, red-zone targets, red-zone carries):

1. Freeze baseline opportunities for the full eligible roster, including players
   not offered by DraftKings; deduplicate by player ID, game and team. Missing
   or conflicting identity, role or inactive status means no adjustment.
2. For confirmed inactive RB/WR/TE players, remove only their identifiable
   baseline opportunities. Retain baseline unattributed team volume as a
   residual (do not make it available to known active players).
3. Allocate the removed opportunities proportionally to the existing positive
   U1 channel shares of roster-confirmed active RB/WR/TE players. Keep team
   totals fixed. If no active recipient has positive prior share, retain the
   removed opportunities as unallocated. Never fabricate a recipient or floor.
4. Fail closed if the baseline attributed total exceeds its team pool, or a
   proposed allocation violates nonnegative finite counts, sum conservation,
   red-zone opportunities <= corresponding total opportunities, or role identity.
   Preserve the residual and every reason in the private receipt. Inactive QB
   events are ineligible for this challenger; existing QB and teammate holds stand.
5. Derive yards/receptions only from the unchanged frozen U1 per-opportunity
   rates and distributions applied to the new opportunity means. No weather,
   team efficiency, passing volume, distribution-width or price-driven tuning.

This is one deterministic candidate (no fitted coefficients or alternative
allocation grids). A different specification requires a new preregistration and
fresh forward population; no retrospective selection of positions or thresholds.

## Evidence and forward protocol

- Starts 2026 REG Week 15, ends after 2027 REG Week 8. If the sample minimum is
  not met, the result is INCONCLUSIVE; no window extension without a separate
  preregistration made before reading results.
- Freeze baseline and challenger outputs for **every** eligible projected
  roster member before kickoff, including the inactives and unpriced players.
  Store original private source hashes, observed UTC, cutoff, schedule/game
  ID, roster/player IDs, model SHA and complete attempted/rejected denominator.
  Never use current-week play-by-play, end-of-game snaps, later corrections,
  or a post-kickoff inactive list to determine eligibility.
- Evaluation population: all forward team-games with at least one independently
  confirmed pregame inactive skill player with positive eligible U1 opportunity.
  No DK quote requirement for the primary workload test. Both forecasts score
  the same active player/game identities. A player actually inactive or DNP
  remains a documented DNP/VOID or unresolved under the actual evidence rules;
  never silently score missing stats as zero.
- Primary losses: for targets and carries separately, take per-game mean
  absolute player count error on the shared eligible active population. Compare
  candidate minus frozen U1 in each channel. Minimum 30 independent affected
  NFL games and game-cluster ESS >=30 **in each channel**, at least 4 weeks.
  Use equal game weights and paired game-cluster bootstrap (10,000 resamples,
  seed 20261213); two one-sided 97.5% upper confidence bounds (Bonferroni for
  the two primary comparisons). Read once at the fixed end of the window.
- Pass only if both upper bounds <0, both channels meet minimum, and all
  allocation invariants and point-in-time evidence checks pass on all rows.
  If either fails, the existing hold remains. No weaker secondary metric can
  rescue the workload test.
- Price audit, necessary before any release of a held prop: use DK-only,
  two-sided, pregame Muse quotes with authenticated original identity and
  two-source grading. For each listed receiving/rushing family compare
  push-conditional log loss and Brier to frozen U1 and DK no-vig, keep push
  and void denominators, freeze a family-specific protocol before observing
  results, and report edge-size bands and uncertainty clustered by game.
  This workload protocol alone does not certify pricing or profitability.
  Missing prices or missing settlement are explicit NO_DATA/NO_GRADER.

## Acceptance and ownership

The implementation, if authorized, is a separate versioned research adapter,
not a silent change to `research/nfl_usage_props/usage_props.py` or its frozen
parameters. Tests must cover duplicate IDs, removed work, residual and
nonnegative conservation, role mismatches, no eligible recipient,
post-kickoff inactives, and identical baseline/non-affected outputs. Current
#750 holds and risk policy A–E remain binding. No wager release follows merely
from passing the workload test.
