# Preregistration: CBB probability calibration repair (overclaim). PAPER / 0u

**Status:** preregistered, not built. The candidate code does not exist yet. Frozen `models/cbb/sportsedge_cbb_model.py` (blob `8bbe83b`) and the `cbbd_native` pricer are never edited.

**The registration time is the commit time of this file.** Games that tip off before that time are not part of the test.

## What this does and does not overlap

| Window | Engine | Relation |
|---|---|---|
| **PR-CAL-1** (spec `bd32a659…`, registered Dec 8) | Workspace UPE clean-width card path | **Untouched.** It runs to its 60-game verdict as registered. Rows here never count toward it, and it never counts here. |
| **Experiment 2** (score-level recalibration, `recal_params_v1` `26e48134…`) | Workspace, score level | **Untouched.** It is a different layer: it widens projections, while this repair shrinks probabilities. |
| **This registration (CAL-R1)** | The repo CBB card path: `models/cbb/cbb_run_it.py`, independent EV from the `cbbd_native` model probability | The only engine any agent can rerun from this repo. |

## Defect (measured; not used for fitting)

The Dec 6 independent audit (#57 7462944168; graded pool n=524, not on disk here) found:
- probabilities overconfident about 2× in log-odds (Platt slope 0.615);
- the ≥10% EV bucket won 47.2% against 62.5% implied (ROI −9.2%);
- DK no-vig Brier 0.2426 against the model's 0.2574.

Ranking by model–market disagreement promotes the worst rows.

## Candidate (fully specified now; nothing is tuned after registration)

**CAL-R1** is a challenger layer applied after the frozen pricer, to every two-sided full-game main-line row: ML, spread, total and team total.

    logit(p_rep) = logit(p_dk) + K * (logit(p_model) - logit(p_dk)),   K = 0.5

- `p_model` is the frozen model probability the card already uses for independent EV.
- `p_dk` is the DK no-vig probability, using the proportional `no_vig` already in `cbbd_native_score_model.py`.
- Pushes: the frozen push probability is kept, and the win/loss split is renormalised.
- **K = 0.5 is a round prior, not an estimate.** The Dec 6 slope of 0.615 motivates shrinkage, but those are the audited games, so K is not fitted to them.
- **Sensitivity only, never selectable:** K = 0.3 and K = 0.7 are reported alongside.
- EV and ranking use `p_rep`. The owner scope, the exclusions and the lane caps apply unchanged.

## Forward test

- **Rows:** every priced two-sided full-game main-line row on the repo CBB card path, from the first CBB slate captured after this commit. Every priced row is retained; exclusions are counted, never chosen by outcome.
- **Fixed sample:** K_games = 150 gradable games. No extension, shortening or redefinition.
- **Interim harm check:** at 75 games, for harm only. Stop if the 95% CI of the paired per-game log-score difference (CAL-R1 − frozen raw) lies entirely below 0. There is no early pass.
- **Inference:** game-clustered percentile bootstrap, 10,000 resamples, seed 20261212, equal weight per game. Floors per Ruling 08-01 on each read's own subset: K ≥ 30, ESS ≥ 30, no game above 10% of weight. Below the floor a read is INCONCLUSIVE, and the bar is never lowered.
- **Outcomes:** ESPN finals including OT, graded by the repo graders.

## Reads and verdicts (decided now; three reads, no pooling, no alpha adjustment)

| Read | Question | VALIDATED | FAILED |
|---|---|---|---|
| **A: repair** | Does CAL-R1 beat the frozen raw probability? | Paired per-game log-score difference (CAL-R1 − raw) has a 95% CI entirely above 0 | CI entirely below 0 |
| **B: calibration** | Is CAL-R1 calibrated in both directions? | Weighted logistic recalibration slope CI inside [0.80, 1.25] **and** intercept CI inside [−0.125, +0.125] logit | Either CI entirely outside its band |
| **C: edge** | Does CAL-R1 beat DraftKings? | Paired per-game log-score difference (CAL-R1 − DK no-vig) has a 95% CI lower bound above 0, family weights frozen at ML 0.25 / spread 0.25 / total 0.25 / team total 0.25 | Upper bound below 0 |

Anything else is INCONCLUSIVE.

- **A and B validated:** CAL-R1 replaces the raw probability on the card, **still labelled unproven as an edge**.
- **Only C makes a CBB edge claim.** Without C, nothing ships under a validated label.
- **A failed:** CAL-R1 is retired and recorded, and nothing is re-sliced.

## Record

- The public repo ledger holds:
  - row identity (game, book, market, period, side, line);
  - the sha256 of the private capture file;
  - `p_model`, `p_rep` and the outcome.
- DK prices and original quote files stay in the private archive. Read C runs from that archive and publishes aggregates only.
- Per-slate hashes are committed before any game on the slate finishes, and rows are never edited.
- Any change to the frozen pricer, the alias map, K or the row universe restarts the window under a new registration.

## Addendum 1 (2026-12-12, before any window row): `p_rep` privacy

This addendum changes data handling only. K, the sensitivity values, the window, the reads, the floors and the seed are unchanged.

- The Record section above listed `p_rep` in the public ledger. That is withdrawn. K is public, so `p_model` plus `p_rep` would let anyone back out the DK no-vig probability exactly.
- What goes where:
  - Public row: identity, `capture_sha256`, `p_model_win`, `p_push`, outcome, and `private_row_sha256`, a sha256 commitment to the private row.
  - Private row (0600 archive): price, `p_dk`, `p_rep` and the K=0.3/0.7 sensitivity values.
- Implementation: `research/cbb_calibration/cal_r1.py`, tested by `test_cal_r1.py`.
- Reads A, B and C all run from the private archive and publish aggregates only.
