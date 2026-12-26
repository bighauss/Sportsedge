# CBB-E1 efficiency-drift challenger: implementation, gaps and status (PAPER / 0u)

**Preregistration:** `docs/research/CBB_STATISTICAL_CHALLENGERS_PREREG_20261224.md` section 2,
sha256 `42d3d83ce745ed2b5319e877ac347ba5bc64c2b34a149ba7e6129dce031453c2` (pinned in `e1.py` and
checked by `test_e1.py`). Inherited protocol: `docs/research/CBB_FINISH_PLAN_AND_VALIDATION_MASTER_20261224.md`
(sha256 `6fd1272c6fdb070e35e8659278e558025038ecd824e40a9919550bf68ed516bf`) and `research/cbb_pace_p1/TEST_PLAN.md`.

**Verdict on the preregistered hold-out: `NO_DATA`.** E1 has not been scored. Nothing here is a
result, and nothing supports an edge or a model weight above 0. The frozen model, P1, the card and
all ledgers are untouched; the official CBB card model weight stays 0.

## What is implemented (fully specified by the prereg)
- `e1.py`: 21-day rolling league PPP over prior finals (tip and final capture strictly before the
  freeze), minimum 30 finals else `NO_MODEL:RECENT_EFF_THIN`; P1's 14-day pace rescale imported
  unchanged from `research/cbb_pace_p1/p1.py`; efficiency scale `PPP_recent_21d / PPP_season`.
  Window and minimum are constants, not tuned.
- `e1_screen.py`: P1's point-in-time ridge replica, 4-day refits, first window 2025-11-24 and split
  (hold-out 2026-01-15 → end of season), imported unchanged from `research/cbb_pace_p1/screen.py`.
  Three arms (baseline, P1, E1) differ only in the rescale. Every attempted game keeps a status
  row. Leak guards fail closed if a training game is at/after the freeze or a test game before it.
  Output is aggregates only, must be named `*_LOCAL*`, and is written 0600.
- Preregistered rule: (1) |E1 total bias| ≤ 0.75; (2) E1 total MAE strictly below baseline **and**
  P1; (3) E1 Over/Under log loss and Brier below the baseline's at the DK closing total. Any FAIL →
  `KILLED`. Game-date cluster-bootstrap 95% CIs (2,000 draws) for E1 bias, E1 − baseline and
  E1 − P1 MAE, and E1 − baseline O/U log loss / Brier.

## Gaps in the preregistration (written down, not resolved by tuning)
- **G1 — DK no-vig in criterion 3 is NO_DATA.** CBBD `lines` hold the DK closing total but no
  Over/Under prices, so DK no-vig probabilities cannot be formed. They are never assumed at −110.
  E1 therefore cannot fully pass; the best attainable verdict is
  `NOT_KILLED_INCOMPLETE:C3_DK_NOVIG_NO_DATA`.
- **G2 — Predictive SD for criterion 3 is not stated.** Implemented as P1 did: each arm's total
  residual SD from the fit split only (before 2026-01-15). Pushes at an integer DK total are
  excluded from the O/U scoring and counted.
- **G3 — Holm-Bonferroni across M = 8 families** needs the other families' p-values on the same
  slates; it cannot be applied to E1 alone. Not implemented; required before any promotion.
- **G4 — Bootstrap seed** is not stated; `20261224` (prereg date) is used. P1 used 20261221.
- **G5 — "Frozen baseline"** is taken as P1's baseline arm (ridge replica with frozen pace), since
  criterion 2 compares against P1's screen. CBBD's own ratings are not point-in-time (audit D6).

## Interpretation choices where the formula is silent (flag for the preregistrant)
- **I1 — HCA.** The formula shows only `OFF_h + DEF_a − PPP_season`. HCA is kept outside the
  efficiency rescale, exactly as P1 keeps it outside the pace rescale:
  `home' = (home_P1 − hca/2)·e + hca/2`, `away' = (away_P1 + hca/2)·e − hca/2`. The total is
  unaffected by this choice; the margin is.
- **I2 — League PPP pooling.** Pooled: sum of both teams' points / sum of both teams' possessions
  over the window (season-to-date for `PPP_season`), not a mean of per-game ratios.
- **I3 — `OFF_h + DEF_a − PPP_season`** is read as the replica's expected efficiency
  `mu + O_h + D_a` (the `/1` in the prereg is taken as a no-op).

## Why the hold-out was not scored
- The prereg's data are P1's: CBBD season-2026 `games/teams` and `lines`. Neither is on this box
  (local CBBD season-2026 lines stop at 2026-01-06, before the hold-out; no season-2026 boxes).
- The CBBD free key is a pool shared with football: `/info` on 2026-12-26 showed 22 of 1,000
  monthly calls left (reset 2027-01-01). A season pull needs about 5–6 calls (≥ 4 box-score
  windows under the 3,000-row cap, 1 lines window), and a CBB RUN IT uses 16. The pull was not
  made, pending an owner decision on spending the shared pool.
- Pipeline smoke only (not prereg data, not a verdict): on local season-2027 data (Nov 1 – Dec 19,
  2,484 games, pre-hold-out) the screen ran end to end and produced a status row for every game.

## H2 (stratified PIT HCA): specified enough to run?
**No.** Gaps: deciles of the rating gap vs. the continuous `clip(|m̂|, 0, 20)` form disagree;
ridge λ and the shrinkage target's estimation are unstated; the "prior season's stratified mean"
needs season-2025 data; the neutral-site venue registry is named but not pinned; "frozen
baseline" is undefined; "improves toward DK close" for MAE has no metric; log loss / Brier name
no market (spread or ML) and the CBBD capture holds no DK spread prices. **Existing data:**
season-2026 boxes are not on the box and season-2026 DK lines stop before the 2026-01-15
hold-out, so H2 cannot run on local data either.
