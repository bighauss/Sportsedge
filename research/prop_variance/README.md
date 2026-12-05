# NFL player-prop variance: walk-forward calibration (Nov 28 2026)

PAPER research only. These are proxy lines, not sportsbook lines; this measures the
**shape and width of the outcome distribution**, not edge vs DraftKings.
**NFL only.** CFB must be fitted separately on CFB player data (not yet available here;
CFBD requires an API key in this session).

## Data
Public nflverse weekly player stats (`player_stats_2018..2024.csv.gz`,
`stats_player_week_2025.csv.gz` saved as `ps_2025.csv.gz`), REG+POST. Input digests are in
`INPUT_SHA256SUMS`. The data is not committed.

## Method
- Point forecast: EWMA (alpha 0.35) of the player's **prior** eligible games only, after
  at least 3 of them. Eligibility thresholds: pass 15 attempts, rush 5 carries, rec 3 targets.
- Fit on 2018–2022. Score on **untouched 2023–2025**.
- Proxy thresholds at f×{0.75, 0.90, 1.00, 1.10, 1.25}, rounded to .5.
- Three distributions compared: SportsEdge fixed SD fraction (`PROP_SD_FRAC`), a fitted
  power-law normal, and the empirical train ratio Y/f by forecast bin.

Reproduce: `python research/prop_variance/fit_nfl_prop_variance.py ps_*.csv.gz`

## Holdout results (2023–2025)
| Stat | n | Mean f | RMSE | Current frac | Implied frac | ECE fixed | ECE power-normal | ECE empirical | Log loss fixed → empirical |
|---|---|---|---|---|---|---|---|---|---|
| pass_yds | 1,619 | 229.3 | 75.8 | 0.28 | 0.33 | 0.027 | 0.029 | **0.006** | 0.621 → 0.604 |
| rush_yds | 3,054 | 52.5 | 32.0 | 0.45 | 0.61 | 0.057 | 0.051 | **0.014** | 0.671 → 0.657 |
| rec_yds | 7,285 | 44.9 | 31.6 | 0.50 | 0.70 | 0.060 | 0.055 | **0.013** | 0.679 → 0.654 |
| receptions | 7,285 | 4.0 | 2.07 | 0.40 | 0.52 | 0.039 | 0.030 | **0.015** | 0.650 → 0.647 |

**Direction of the error (fixed fraction, holdout):** for lines at or below the forecast, the
model overstates P(over):
- rush_yds: +9.1 / +7.6 / +6.4 pts at 0.75f / 0.90f / 1.00f
- rec_yds: +10.0 / +8.4 / +6.3 pts
- receptions: +5.1 / +5.1 / +4.2 pts
- pass_yds: +4.0 / +3.2 / −0.2 pts

The median outcome is 0.89f (rec) and 0.91f (rush). The distribution is right-skewed, so a
symmetric normal centred on the mean makes **overs look better than they are**. Widening
the SD alone (the power-law fit) barely helps. The shape has to change.

## Findings / required changes
1. Replace the symmetric normal with a skewed, empirically calibrated distribution per
   stat (ratio quantiles here; a fitted gamma/negative-binomial is the next candidate).
2. Until then, treat prop **overs** at or below projection as biased by 4–10 pts.
3. Non-participation (DNP or in-game injury) is not in this data, so real downside is
   *larger* than shown.
4. Correction to an earlier #57 estimate: pass_yds width was overstated (+18% measured, not +37%).

## Gamma candidate (added Nov 30, same split, same proxy lines)
Train-only fit: mean = m·f, where m is the train mean ratio; var = a·μ^b, with the same
log-moment regression as the power law. Holdout ECE / log loss:

| Stat | gamma ECE | gamma log loss | empirical ECE | power-normal ECE |
|---|---|---|---|---|
| pass_yds | 0.053 | 0.623 | 0.006 | 0.029 |
| rush_yds | 0.039 | 0.670 | 0.014 | 0.051 |
| rec_yds | 0.048 | 0.680 | 0.013 | 0.055 |
| receptions | 0.034 | 0.653 | 0.015 | 0.030 |

**Negative result:** gamma with power-law variance does **not** beat the empirical ratio on any
stat. Its log loss is no better than the fixed-fraction normal. Skew alone is not enough; the
width fit (log-moment, power law) is too narrow, which is the same failure as the power-normal.
Recommendation stands: use the train-fitted empirical ratio quantiles for pricing. Don't use
gamma unless its variance is refit (for example by MLE or by matching train ratio quantiles) and
it is re-scored on this holdout. The fixed, power-normal and empirical numbers above reproduce
byte-identically from the recorded inputs.
The committed JSON predates the gamma keys. Re-run the script with `--out` to regenerate it (~1 s).

## Frozen empirical-ratio pricer (added Dec 5, `empirical_ratio_pricer.py`)
The train-only (2018–22) ratio quantiles (201 per stat × forecast bin) are rebuilt from the public
inputs. Their SHA-256 is pinned in the holdout report (`4f253d8a…`). The table itself is not committed;
regenerate it with `--table-out`. `price(table, stat, f, line)` returns P(over), P(push) and P(under).
- Whole-number lines get push mass, using a continuity correction on the ratio scale (Y ≤ k ⇔ R ≤ (k+0.5)/f).
- A forecast outside every fitted bin is priced from the nearest bin and flagged `EXTRAPOLATED_BIN`. The #571 scorer dropped these lines.
- **NFL only. Never apply this table to CFB.**

Holdout 2023–25 on the same proxy lines. All lines are priced; the #571 column covers only the lines it scored:
| Stat | lines | extrapolated | ECE | log loss | #571 ratio ECE / log loss (n) | push pred / obs (whole lines) |
|---|---|---|---|---|---|---|
| pass_yds | 8,095 | 0 | 0.0062 | 0.6040 | 0.0064 / 0.6040 (8,095) | 0.0050 / 0.0037 |
| rush_yds | 15,270 | 545 | 0.0166 | 0.6555 | 0.0135 / 0.6572 (14,725) | 0.0142 / 0.0143 |
| rec_yds | 36,425 | 145 | 0.0119 | 0.6539 | 0.0133 / 0.6544 (36,280) | 0.0148 / 0.0145 |
| receptions | 36,425 | 40 | 0.0150 | 0.6467 | 0.0148 / 0.6467 (36,385) | 0.2109 / 0.2049 |

Reproduce: `python research/prop_variance/empirical_ratio_pricer.py ps_*.csv.gz --table-out … --report-out …`.
The inputs match `INPUT_SHA256SUMS`.
Known defect: the forecast-size bins were designed for yards, so every receptions forecast (<10) falls in a single bin, and receptions shape does not vary with volume. Re-bin receptions before any wiring.
The pricer is not wired into any live pricing path. Wiring it into NFL props still needs review, and real DK prop lines with graded results to score against. DNP risk is still excluded.

## v2: per-stat forecast bins (receptions re-binned)

Defect fixed: v1 used yardage edges `(0,10,25,50,100,200,inf)` for every stat, so all receptions
forecasts (train range 0.35–13) fell in the single bin `[0,10)` and the ratio distribution
ignored forecast size. v2 adds `EDGES_BY_STAT["receptions"] = (0,2.5,3.5,4.5,6,inf)`, fixed by hand
from TRAIN-season (2018–22) forecast octiles only. Yardage edges are unchanged. The table now
serialises `edges_by_stat`; a v1 table with a shared `edges` list still prices.

Holdout 2023–25, proxy lines (not DK), same 36,425 receptions lines:

| receptions | Brier | log loss | ECE | whole-line push pred / obs |
|---|---|---|---|---|
| v1 (one bin) | 0.22742 | 0.64669 | 0.0150 | 0.2109 / 0.2049 |
| v2 (5 bins)  | 0.21822 | 0.62630 | 0.0132 | 0.1978 / 0.2049 |

pass/rush/rec yards: byte-identical scores to v1. Table SHA-256 (v2):
`13fd04d8037b0520efe15921b55b1264c408d751bd00b6597e02f840c127c984`. Report reproduces
byte-identically on two runs from inputs matching `INPUT_SHA256SUMS`.
Remaining: push mass now slightly under-predicted on receptions (−0.7 pt); still no DNP data,
no real DK lines, not wired into pricing; CFB needs its own fit.
