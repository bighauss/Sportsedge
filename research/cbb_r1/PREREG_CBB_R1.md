# Preregistration: CBB-R1a team-total dispersion challenger

Status: **PAPER / 0u.** Registered 2026-12-12, on the owner's word ("approval to do and change and repair fix anything").
The frozen CBB model, pricer and card are unchanged; R1a is a side-by-side challenger, never the card of record.

## Candidate
- Team-total SD = `sd_total × 0.60`. The frozen value is `1/√2 ≈ 0.707`, giving 12.0 points at `sd_total` 17.
- Everything else is the same as frozen: the admitted rows, projected team means, push rule and DK quotes. Only the team-total SD differs.
- Code: `models/cbb/cbb_r1_challenger.py`. The runner writes `challenger_cbb_r1.json` next to every card.
- Source of 0.60: the 2026-12-12 dispersion audit (`research/audits/score_dispersion_20261212`). The realized team/total ratio was:
  - 0.597 against DK lines, Dec 5–11 (180 games, in-sample);
  - 0.584 against Torvik projections, 2025–26 (5,759 games).
- 0.60 is a round value. It is not tuned on any window game.

## Parts of the audit's CBB-R1 not in R1a, and why
- **Overtime mixture:** deferred. The audit measured overtime against Torvik projections. It has not been checked whether the frozen CBBD-native means, fitted on finals, already include overtime; adding an overtime term could double-count it. That check comes first, then its own registration.
- **1H share 0.474:** no change. The frozen run already fits a point-in-time first-half share (`fit_full_to_first_half`) instead of assuming 0.5.

## Window
- **Rows:** DK main team totals only (`TT_HOME`/`TT_AWAY`), both sides, as admitted by the frozen path. No alternate lines (owner rule, Dec 8).
- **Size:** 150 games, starting with the first slate after this file is committed (2026-12-13).
- **Harm stop at 75 games:** stop and record FAILED if Read A's mean is below 0 with the CI upper bound below 0.
- **Floors:** Ruling 08-01 applies; fewer than 30 games gives INCONCLUSIVE.
- The window is not extended, shortened or redefined. A change to the factor, the frozen pricer or the row universe restarts it under a new registration.

## Reads
- Each read uses a game-clustered bootstrap: 10,000 resamples, seed 20261214, 95% percentile CI. Pushes are excluded and counted. Probabilities are conditional on no push.
- **A:** per-game mean log-score(R1a) − log-score(frozen).
  - VALIDATED if CI lower > 0.
  - FAILED if CI upper < 0.
  - Otherwise INCONCLUSIVE.
- **B:** log-score(R1a) − log-score(DK no-vig). An edge claim needs B VALIDATED.
- **C (descriptive only):** the realized team/total residual ratio in the window.
- **Decision:**
  - A VALIDATED: propose the factor as a new frozen pricing config, with owner sign-off.
  - Otherwise: killed and recorded.
  - The scoring code must exist and be tested before the first window grade, implementing exactly these reads.

## Record
- **Public rows:** identity, capture sha256, frozen and R1a model probabilities (pre-market-blend), outcome, and `private_row_sha256`.
- **Private archive:** prices and DK no-vig.
- Per-slate hashes are committed before any game on the slate finishes. Rows are never edited.

## Addendum 1 (2026-12-12, before any window row): overtime check, from code reading
This addendum doesn't change R1a's parameters.
- **Why no overtime mean-shift:** the frozen CBBD-native model (`cbbd_native_score_model.py`, lines 18–19, 196–204) projects possessions from each team's average possessions per game, overtime games included, and scores them with points per possession. The *average* overtime contribution (about 6% of games × the extra possessions) is therefore already in the frozen means by construction. Adding the audit's mean shift would double-count it, so none is added.
- **What stays open:** overtime's effect on the total's **tail shape**, as a mixture rather than a normal distribution. It's a low priority and would need its own registration.
- This was a code reading, not a run: the CBBD API is unreachable from the build environment.
