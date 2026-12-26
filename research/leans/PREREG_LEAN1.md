# LEAN-1: daily Leans selection rule (PAPER, 0.25u, UNPROVEN)

**Owner go:** 2026-12-26 ~18:33Z ("Go and recalibrate this goes for every market and model"; "This goes for MLB CFB cbb nfl pga").
**Locked:** 2026-12-26 18:34Z, before any LEAN-1 result. Rule code `research/leans/lean1.py`, sha256 `7ac27774174a243eef2212de7c623d705d30ceee3fc70e4662024aed5d346e4a`.

## Rule
1. **Candidates:** every DK two-sided row the sport's runner priced, after the owner's price caps, ML band and holds.
2. Rank by the **model's own EV** at the DK price (`ev_raw`, unblended), and keep EV > 0.
3. At most **one pick per market family**: FG side, FG total, 1H side, 1H total, each team total, each prop market.
4. **Top 3 per game.** 0.25u paper each.
5. Write the picks to the private Drive leans folder **before** the event starts. Grade them at the recorded DK price: W/L, push = refund.

The owner-ruled card weights are **unchanged** (CFB 0.30; CBB pricing 0.25 / selection 0.0; NFL frozen through Week 18), and those cards are recorded separately. LEAN-1 is an experimental forward record, never a validated edge.

## Evaluation
- **Primary:** flat 0.25u ROI over all LEAN-1 picks, with a game-clustered bootstrap 95% CI (B = 2000, seed 20261226). Picks in one game are correlated, so the game is the cluster.
- **Secondary:** model-EV calibration of the picked rows (predicted vs realized win rate), and Brier against the DK no-vig price on the same rows. Per-row outputs are saved privately.
- **Outcome data:** finals come from the permitted grading sources already used by each runner, sha256-pinned at grading time.
- **Verdict:** VALIDATED only if the ROI CI lies entirely above 0 **and** the paired Brier against DK no-vig favours the model, on at least 300 graded picks. RETIRED if the CI lies entirely below 0 at that n. Otherwise there is no verdict yet.
- **Power:** at −110, ROI SD is about 0.95u per unit, so with n = 300 the CI half-width is about ±11% ROI (more after clustering). Only a large edge would show at that n.
- **Partial failure:** a run that misses its pre-event write records no picks for that game. Picks are never added afterwards.

## Not changed by LEAN-1
- Thresholds, caps and weights.
- No pick is added after its result is known, and the rule is not re-tuned on results. Any amendment is a new rule id with the exact diff attached.
