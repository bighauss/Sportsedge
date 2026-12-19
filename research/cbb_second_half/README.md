# PREREG: C2H, the CBB second-half and half-combination challenger (forward only)

Status: **PAPER / 0u, CHALLENGER, NOT ADOPTED, NOT ON THE CARD.** Research only; nothing here is a validated play.
DraftKings is the only benchmark. No CLV. Free/public inputs only; no closing lines or post-capture inputs.

**Freeze:** the commit that adds this file, `fit_2h.py` and `fit_2025_26.json`
(sha256 `ecec5277913958f42d3b3a1d7451044f46631b3abd000f4ced2653c42bebcc44`, pinned in `models/cbb/cbb_c2h.py`).
Frozen C1H (`research/cbb_first_half/`) is not edited and not used by C2H.

## Fit (`fit_2h.py`, inputs local and not committed)

Same construction as C1H `fit_1h.py`: Torvik 2025-26 super_sked pre-game projections joined to ESPN half
linescores; FG expectation = TRAIN OLS calibration of Torvik to the realized final; shares and SDs around
`share x calibrated expectation`. TRAIN = games before 2026-01-15 (n = 2,584), HOLD = from 2026-01-15 (n = 2,542).

Join deviation: C1H joins on names through a Torvik forward module that is not present locally, so C2H joins on
(ESPN UTC date or the day before, final-score pair) and keeps unique matches only (5,126 joined, 1,174 unmatched).

**Overtime:** DK lists CBB second halves as "2nd half incl. OT". No settlement document in this repo verifies it,
so the priced 2H is final minus 1H (`OT_INCLUDED_ASSUMED`). Regulation-only 2H is reported for reference.

| Constant (TRAIN) | 1H | 2H incl OT | 2H regulation |
|---|---:|---:|---:|
| share of FG margin s_m | 0.5483 | 0.4517 | 0.4497 |
| share of FG total s_t | 0.4710 | 0.5290 | 0.5208 |
| SD margin | 9.782 | 9.581 | 9.547 |
| SD total | 10.387 | 12.792 | 11.625 |
| SD team points | 7.176 | 8.012 | 7.536 |

1H-2H residual correlation: margin rho_m = -0.043 (holdout -0.104); total rho_t = +0.141 (holdout +0.122).
The 1H refit agrees with frozen C1H (0.4706 / 0.5566 / 9.95 / 10.24 / 7.167) within join noise.

Holdout coverage at TRAIN SD (normal reference 50 / 68.3 / 90):

| Quantity | 0.674 SD | 1 SD | 1.645 SD |
|---|---:|---:|---:|
| 2H margin | 50.2 | 67.8 | 91.5 |
| 2H total | 53.0 | 70.9 | 90.9 |
| 2H team points | 51.3 | 69.5 | 91.1 |
| FG margin (1H + 2H, sd 13.40) | 50.2 | 68.8 | 90.4 |
| 2H minus 1H total (sd 15.30) | 52.3 | 70.5 | 89.8 |

Known limits: holdout mean residuals are not zero (2H margin -1.97, i.e. Torvik over-projects home margin late
in the season); SDs are around a Torvik expectation, so they are conservative (too wide) around a DK anchor;
the normal puts about 3% on a tied regulation at pick'em against a realized OT rate of 4.8% (train) / 6.6% (hold).

## Model (`models/cbb/cbb_c2h.py`)

Anchored on DK's own FG main spread and total from the same board (`NO_FG_ANCHOR` otherwise):
mu_m[k] = s_m[k] x (-home FG spread), mu_t[k] = s_t[k] x FG total, team = (mu_t +/- mu_m)/2.
(1H, 2H) margin and total are bivariate normal with the SDs and correlations above; integer outcomes use
+/-0.5 continuity; whole lines push.

| Market | Rule | Labels |
|---|---|---|
| 2H spread / total / home TT / away TT | univariate 2H | OT_INCLUDED_ASSUMED |
| 2H ML | win if 2H margin >= 1, tied 2H pushes | TIE_PUSH_ASSUMED |
| Team to win both halves | M1 >= 1 and M2 >= 1 | |
| Cover both halves | only with one DK 1H and one DK 2H half-point spread on the board; else NO_DK_HALF_LINES / WHOLE_HALF_LINE_UNSUPPORTED | |
| Highest-scoring half | 2H total - 1H total; TIE = |D| < 0.5 | |
| Halftime / full time (9-way) | (M1, M1 + M2); FT draw = continuity mass at 0 | FT_DRAW_REGULATION_ASSUMED |
| Winning margin bands | FG margin incl OT; tie mass renormalised | TIE_MASS_RENORMALISED |
| Race to X points | not modelled: needs possession-level scoring data | NO_MODEL_NO_POSSESSION_DATA |
| Anything else | | NO_MODEL_C2H_SCOPE |

Market probability: two-sided 2H rows use multiplicative no-vig. Combo rows use no-vig only when the complete
outcome group is on the board (highest-scoring half, HT/FT); otherwise `VIG_INCLUSIVE_PARTIAL_GROUP` and the
row is not scored against DK. Owner pricing exclusions (Tennessee Volunteers; all Illinois college teams,
as in C1H amendment A1) are applied by the caller before pricing; such rows are not scored.

## Frozen forward test

- **Population:** every DK morning capture dated on or after the freeze date whose hash comment receipt was
  posted before cutoff (same receipt rule as C1H), all two-sided DK 2H Spread, 2H Total and 2H Team Total rows
  with an FG anchor. Graded with ESPN linescores (2H = final minus 1H). Pushes excluded.
- **Primary metric (k = 1):** mean log loss of C2H minus DK no-vig, 2H Spread/Total/Team Total pooled.
- **Secondary (reported separately, not part of the primary test):** 2H ML; highest-scoring half and HT/FT
  where the full DK group is captured; other combos are reported vig-inclusive only.
- **Inference:** game-clustered bootstrap, 2,000 reps, seed 20261214, two-sided alpha = 0.05. C2H passes only
  if the upper 97.5% bound of the log-loss difference is below 0.
- **Stopping:** 800 graded primary rows from at least 250 games, or 2027-03-08, whichever is first.
- **Futility:** at 400 rows, a point estimate worse than DK by more than 0.01 records FAILED and retires C2H.
- **Not allowed:** refitting after the freeze, captures without a before-cutoff receipt, backfilling, closing
  lines or any post-capture input. A pass is evidence for review only; promotion stays under RISK_POLICY.md
  gates A-E. PAPER / 0u throughout.

Re-run the fit: `python3 -I fit_2h.py SUPER_SKED.csv SCOREBOARD_DIR OUT.json`
