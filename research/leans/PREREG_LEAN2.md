# LEAN-2 (supersedes LEAN-1): daily Leans selection rule (PAPER, 0.25u, UNPROVEN)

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

## Amendment A1: LEAN-1 becomes LEAN-2 (2026-12-26 ~18:52Z, before any lean was graded)
**Owner, 18:50Z:** "I don't and never will do ALTS that are +226 +241 -333 I told you that already." This is the Dec 13 scope ruling (alts and long odds are parlay/SGP only) together with the Dec 26 ML band ("never a +300 dog or a −200 favorite").

**Exact change:** `research/leans/lean2.py`, sha256 `776e371ad3a5f2ce99dfeda772486fcb83963930d3555d8b2c62beaad116006d`:
```
+MIN_PRICE, MAX_PRICE = -179, 199
+def in_scope(r):
+    if r["market"].strip().lower().startswith("alt"): return False
+    a = float(r["odds"])
+    return MIN_PRICE <= a <= MAX_PRICE
-        if float(r["ev_raw"]) <= 0: continue
+        if float(r["ev_raw"]) <= 0 or not in_scope(r): continue
```
**Also added:** `held_filter.py` drops the rows the runner withheld, so that step 1 ("after holds") is mechanical.

**Grading:** every LEAN-1 entry is void and never graded. The latest LEAN-2 entry written before each kickoff is the one graded.
