# NFL props: two-sided no-vig market anchor (challenger P2S-1). Test plan. PAPER / 0u

Written 2026-12-12, before any two-sided capture exists. Owner ruling (via the agent the owner
delegated to): yes. The frozen runner is not edited by this plan.

## What changes, and what does not
- **Frozen (card of record, untouched):** `models/nfl/runit_ledger.py::prop_row`. The market
  probability of "k+" is `min(.97, implied(price) / ONE_SIDED_VIG)` with `ONE_SIDED_VIG = 1.045`
  assumed (`vig_basis = assumed_one_sided_1.045`).
- **Challenger P2S-1:** the same `prop_row` arithmetic (same inversion to a market mean, same
  whole-game ratio scaling, same cv/elasticity, same `BLEND_MODEL`, `EV_MIN`/`EV_MAX`, same
  contradiction filter), with **one** substitution: `pm` = the two-way no-vig probability of
  the Over, `imp(over) / (imp(over) + imp(under))`, from DK's posted Over and Under on the
  same line in the same capture. Nothing else is varied.
- Over X.5 maps to rung `k = X + 1` (the frozen runner's "k+" convention).

## Input (Muse's capture files)
`player,team,game,market,line,over_price,under_price,capture_time_ct,book`; `game` is
`AWAY @ HOME` in DK codes; `book` is a constant column kept for the enrollment format and
must equal `DK` (any other value is rejected, counted).
- A row enters the paired sample only if both prices are valid American odds and the
  no-vig sum `imp(over) + imp(under)` lies in (1.00, 1.15]; otherwise `QUOTE_INSANE`.
- Duplicate (player, market, line, capture) with differing prices: `CONFLICTING_DUPLICATE`, both out.
- Capture after kickoff: `POST_KICKOFF`, out.
- Window used per game: the **last capture strictly before kickoff**. Chosen now, not later.
- Families with no frozen model (attempts, completions, anytime TD) are logged
  `NO_MODEL` with row counts. Ladder-only rows (supplement file) are not in the paired sample.
- Original bytes are kept with sha256; files carry prices and stay private. Public
  reports give counts and aggregate scores only.

## Outcomes and grading
Player finals from the nflverse `player_stats` release (free, public), confirmed against the
ESPN game summary box score: the two-source rule applies; a disagreement holds the row with a
named reason. A player who does not play is `VOID`, out of every metric.
**Not built yet:** this prop grader is a named gap (`NO_GRADER`) until it lands test-first.
No result is reported before it exists.

## Reads (fixed now)
- **Primary:** per row, log loss of the Over market probability against the outcome:
  frozen `pm_1sided` vs challenger `pm_2sided`, paired on identical rows. Statistic: mean
  difference (2-sided minus 1-sided), 95% bootstrap CI resampled **by game** (10,000 draws,
  seed 20261213).
- **Secondary (reported, not decisive):** Brier on the same pairs; how many rows change card
  status between the two versions; paper ROI at the DK price of each version's qualified rows
  (flat 1u paper, PAPER / 0u). No CLV (owner rule).
- **Under side:** the challenger can also price Unders; those rows are logged as a separate
  shadow stream and get their own later verdict. They are not mixed into the primary read.

## Sample and stops
- Minimum before any read: **300 graded paired Over rows from at least 2 NFL weeks and 20 games.**
  Reads are taken once, at that point; no peeking-based stop on the primary.
- Harm stop: none needed for the card (the frozen runner keeps making every pick). Data stop:
  if more than 20% of captured rows in a week fail quote sanity, that week is set aside and
  reported, not repaired by hand.

## Verdict
- **SUPPORTED** if the primary CI lies wholly below 0 (two-sided anchor has lower log loss).
  That makes a **proposal** to change the frozen runner, with its own preregistered forward
  window; promotion is the owner's word alone.
- **KILLED** if the CI lies wholly above 0. **INCONCLUSIVE** otherwise; recorded either way.

## Known limit, stated up front
Standard item 4.2 asks for a design screen on a full past season. No free, point-in-time source
of historical two-sided DK prop prices exists, so that screen is `NO_DATA`. This window is
therefore measurement-only; a SUPPORTED result is evidence for a proposal, not a promotion.
