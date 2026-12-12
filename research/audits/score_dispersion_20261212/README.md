# Score-dispersion audit across CBB, CFB and NFL (2026-12-12). PAPER / 0u, AUDIT ONLY

No model, config or frozen file is changed by this folder. The numbers are measured from free public data, and the scripts here reproduce them.

## Results

| sport | source (predictor → outcome) | games | margin SD | total SD | team SD | team/total | constant in code |
|---|---|---|---|---|---|---|---|
| CBB | DK main spread + total, morning captures Dec 5–11 2026 → ESPN finals | 180 | 11.36 | 17.40 | 10.39 | **0.597** | `cbb_pricing`: sd_margin 12.5, sd_total 17.0, team factor **0.707** (team SD 12.0) |
| CBB | Torvik 2026 super_sked projections → finals (D1 only) | 5,759 | – | 16.99 | 9.92 | **0.584** | same |
| CFB | closing spread + total (DK > ESPN Bet > Bovada), cfbfastR-data 2022–25 → finals | 4,987 | 15.29 | 15.78 | 10.99 | 0.696 | `sportsedge_cfb_model`: 15.5 / 15.0 / 11.0 |
| NFL | nflverse spread_line + total_line 2018–25 → finals | 2,227 | **12.75** | 13.18 | 9.17 | 0.696 | `runit_ledger` / `key_number_margin`: SD_MARGIN **13.5**, SD_TOTAL 13.0 |

## Findings
1. **CBB team totals are priced too wide.**
   - `cbb_pricing.team_total_sd_factor` = 1/sqrt(2) assumes independent team scores.
   - In CBB, team-score residuals are positively correlated: corr 0.40 vs DK lines, 0.51 vs Torvik projections.
   - Team SD is about 0.60 × total SD, not 0.707. The current factor gives team SD 12.0 against about 10.4 realized, so team-total and team-total-ladder probabilities are pulled toward 50%.
   - CFB and NFL team residuals are nearly uncorrelated (corr 0.03), so their about-0.70 ratios are right.
2. **CBB totals have no overtime term.** In 2025–26 (5,759 D1 games):
   - P(OT) was 0.060.
   - The mean total residual against Torvik projections was +25.0 in OT games vs +4.1 in regulation games.
   - The total SD is 16.0 for regulation only vs 17.0 for all games.
   - A regulation-mean model misses about 1.3 points of mean and the right tail. DK lines already include OT, so this applies to model means, not to market lines.
3. **CBB first-half share is 0.474, not 0.5.** That's the pooled share over 1,941 regulation games from ESPN half linescores, a 1-in-3-days sample of 2025–26.
   - `sportsedge_cbb_model.H1_FRAC` = 0.47 is consistent.
   - Any path that assumes 0.5 overstates 1H team totals by about 1.9 points.
4. **Legacy `sportsedge_cbb_model.py`** (frozen; used by the display and projection_bridge) has SD_TOTAL 11.0 against about 17 realized. Any probability it emits for totals is badly overconfident. Frozen; flagged only, not changed.
5. **NFL margin SD 13.5 is about 6% wider than realized (12.75).** Spread and ML probabilities are slightly flattened. The total SD is fine.
6. **CFB constants check out:**
   - margin 15.29 vs 15.5;
   - team total 10.99 vs 11.0;
   - the total is slightly tight, 15.78 vs 15.0 (about 5%).
7. **CBB alternate lines** are still priced as ladders in `cbb_pricing` (Alt Spread / Alt Total). Owner card law (brief, Dec 12) says no CBB alternate lines at all. That's flagged for the card path's owner; this audit doesn't change it.
8. **PGA** projections come only from the DataGolf feed, which is paid and key-gated. Under the free-data rule it is inactive: NO_DATA.
9. **MLB** is in its off-season; not audited here.

## Caveats
- The CBB DK sample is 180 games over 7 days. The Torvik super_sked projections may not be strictly pregame snapshots: their mean total residual is +5.4, so the projections run low. Both sources agree on the team/total ratio (0.58–0.60), which is the claim made here.
- These are calibration-structure measurements, not edges. A repair is a challenger (config) that must pass a preregistered forward test against both the current config and DK no-vig before any adoption.

## Proposed challengers (not built and not adopted; each needs a preregistration)
- **CBB-R1:**
  - team_total_sd_factor 0.60, fit in-sample on Dec 5–11 DK lines; forward from Dec 12.
  - OT mixture on model-mean totals and team totals: P(OT) by |spread| bucket, about +21 points per OT game (measured above: +25.0 vs +4.1).
  - 1H share 0.474.
- **NFL-R1:** SD_MARGIN 12.75 for normal-approximation paths; key_number_margin already models discreteness.
- **CFB-R1:** SD_TOTAL 15.8.

## Reproduce
- `cbb_dk_line_residuals.py <torvik_forward dir> <scratch dir>`: needs the local DK captures (private, never committed) and ESPN finals.
- `cbb_torvik_residuals.py barttorvik 2026_super_sked.csv`
- `cfb_closing_residuals.py`: run inside a sportsdataverse/cfbfastR-data checkout.
- NFL: inline in the audit log; it uses nflverse games.csv spread_line and total_line.
