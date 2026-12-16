# Preregistration — N2-NGS challenger (written Dec 6, 2026, BEFORE any outcome was joined to a feature)

PAPER / 0u / NON_COUNTED. Build + test only. NOT adoption. Frozen artifacts untouched:
sportsedge_v5.py, N2, N1, P1R-B are read-only references; the challenger is a successor
built alongside them. Owner go: Dec 6, 2026 ("Do what you recommend for all", then
"Ok you do it.... go").

## Construction

Challenger projection = N2 projection × f_NGS, priced with the SAME pricer table as N2
(P1R-B's table: base empirical-ratio table with the receptions bin split), so frozen N2
is the matched comparator on every row.

f_NGS is fit by OLS without intercept on (actual − N2 projection) over TRAIN player-games,
with the NGS feature block as regressors scaled by the N2 projection (same form as N1/N2's
own multiplier fits): residual ≈ projection × (β · x), f_NGS = max(0.2, 1 + β · x).

## Features (fixed here; weekly NGS rows only, week < game week, season-to-date rebuilt)

Receiving (for Receptions and Receiving Yards):
- target-weighted STD avg_separation
- target-weighted STD avg_yac_above_expectation
- target-weighted STD avg_intended_air_yards
- target-weighted STD catch_percentage
Rushing (for Rushing Yards):
- carry-weighted STD rush_yards_over_expected_per_att
- carry-weighted STD percent_attempts_gte_eight_defenders
Each feature is shrunk toward its position-group mean with shrinkage weight
n_qualified_weeks / (n_qualified_weeks + k), **k = 4 fixed here**. A player-game with no
qualifying NGS week before the game is NGS_NOT_QUALIFIED: all features 0 plus a
qualified-weeks-count flag included as its own regressor. Nothing is imputed.

## Fit / evaluation split (as ordered)

- TRAIN: seasons 2018–2024 (fit f_NGS; N2 projections from the frozen chain —
  P1 projector HL=8/K=1 × m1 committed N1 coefficients × m2 committed N2 coefficients,
  priced by the P1R-B table fitted on 2018–2022 pairs, exactly as the frozen code does).
- DEV: season 2025, run ONCE — **suspended by the pre-outcome audit amendment below.**

## Adoption bar (unchanged from the owner's prompt; applies whenever a valid DEV exists)

Beat BOTH frozen N2 AND the DK no-vig market on log loss and Brier, one-sided paired
test, alpha = 0.05 / k with k = 3 markets tested (Receptions, Receiving Yards,
Rushing Yards) → alpha = 0.0167 per market. The low-line (< 20) receiving-yards subset
is reported separately in any DEV (the Part 1 diagnosis fault lives there). A fail
retires the challenger permanently. A pass is still not adoption — it earns a
forward-enrollment proposal to the owner.

## Pre-outcome amendment A1 (Dec 6, 2026 — from AUDIT.md, written before any fit)

DEV 2025 cannot run: (1) the NGS release is a single current vintage, so 2025 features
cannot be shown point-in-time (0% strictly provable); (2) no 2025 DraftKings prop lines
are retrievable, so the market half of the bar has nothing to score against. Design is
therefore FORWARD-ONLY: the TRAIN fit proceeds as construction; judgment happens on
forward-enrolled rows from Dec 6, 2026 onward, under the N2 enrollment gate, with the
daily NGS pull manifest as the vintage record. This amendment changes no feature, no
coefficient form, and no part of the adoption bar.

## Reconstruction validation gate (binding on this build)

The frozen chain is re-implemented in this build's own code (repo code is read, never
executed). Before any TRAIN fit is trusted, the re-implementation must reproduce the
frozen chain's probabilities on today's 200 enrolled rows: |Δp| ≤ 0.005 on ≥ 95% of
rows for both p_b and p_n2. If it cannot, the fit does not run and the mismatch is the
reported blocker.
