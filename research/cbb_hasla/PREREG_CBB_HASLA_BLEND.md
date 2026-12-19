# Preregistration: CBB Haslametrics margin blend (H1). DRAFT, build not authorised

Status: **PAPER / 0u. Drafted 2026-12-12. Building needs the owner's word.**
Nothing here changes the frozen CBB model (blob `8bbe83b`) or its pricer.
Until there is a VALIDATED verdict, Hasla is a cross-check (daily capture from 2026-12-13) and a no-stake challenger shown next to the card. It is never the card of record.

## Candidate H1 (fixed before any window row)
- **Projected margin:** `m_H1 = 0.70 * m_frozen + 0.30 * m_hasla`, using the same home-court convention as frozen.
  - 0.70/0.30 is the panel's earlier proposal, used as a round prior. It is **not fitted**.
  - 0.50/0.50 and 0.85/0.15 are reported as sensitivity checks only and can never be selected.
- **Scope:** full-game spread and moneyline only. The Hasla puller gives margins only, so totals, team totals and 1H stay frozen and are outside H1.
- **Everything else is identical to frozen:** margin SD, push handling, the market blend and the caps. Only the margin input differs.

## Point-in-time and data rules
- The Hasla snapshot is captured before the slate's first tip, with its UTC capture time and sha256 recorded. A snapshot taken after any game on the slate has started is refused for that slate.
- A game with no Hasla coverage is `NO_DATA` and is excluded from **both** arms, so the frozen and H1 arms always score the same rows.
- Before the window opens, the puller must be committed to the repo as the single canonical implementation, with its file hash recorded here. Free/public source only; no hidden endpoints.
- Tonight's (2026-12-12) Hasla-priced card came before this registration and is **not** a window row.

## Window
- **Size:** 200 games with DK main-line spread and moneyline quotes captured in the same capture the frozen card uses. Every row scored is one game, market and side, with both sides of the DK pair kept.
- **Start:** the first slate after this file is committed with the puller hash filled in and the owner's word recorded.
- **Interim harm check at 100 games:** stop and record FAILED if Read A's mean is below 0 with the CI upper bound below 0.
- **Floors:** Ruling 08-01 applies. Fewer than 30 games, or one game holding more than 10% of the weight, gives INCONCLUSIVE.
- The window is not extended, shortened or redefined. A change to the weights, the puller logic, the frozen pricer or the row universe restarts it under a new registration.

## Reads
- Each read uses a game-clustered bootstrap: 10,000 resamples, seed 20261213, 95% percentile CI. Pushes are excluded and counted.
- **A (does H1 improve on frozen?):** per-game mean of log-score(H1) − log-score(frozen) on the no-push-conditional cover/win probability.
  - VALIDATED if CI lower > 0.
  - FAILED if CI upper < 0.
  - Otherwise INCONCLUSIVE.
- **B (edge vs DK):** the same difference, with DK no-vig in place of frozen. Spread and moneyline are weighted 0.5 each. An edge claim needs B VALIDATED, and A VALIDATED alone does not allow one.
- **C (descriptive only):** MAE of the margin vs the final margin, for frozen, Hasla-only and H1.

## Decision
- **A VALIDATED:** H1 may be proposed to replace the frozen spread/ML margin. That takes a new frozen version, owner sign-off, and labels stating whether B validated.
- **A FAILED, or INCONCLUSIVE at 200:** H1 is killed and recorded as such. Hasla stays a cross-check only.
- **Interaction with CAL-R1:** CAL-R1 scores the frozen pricer and is unaffected. If both validate, the combination needs its own registration.

## Record
- **Public rows:** identity (game, book, market, period, side, line), the capture sha256, the Hasla snapshot sha256, the pre-market-blend `p_frozen` and `p_H1`, the outcome, and a `private_row_sha256` commitment.
- **Private rows** hold the price, the DK no-vig probability and the post-blend probabilities. Post-blend values together with the public blend weight would reveal the DK price. Reads B and C publish aggregates only.
- Per-slate hashes are committed before any game on the slate finishes. Rows are never edited.
