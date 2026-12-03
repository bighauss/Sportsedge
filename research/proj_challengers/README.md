# proj_challengers — separate challenger projections (PAPER / 0u / NON_COUNTED)

Never edits frozen models. Each challenger: PREREGISTRATION.md committed and pushed before results, pure functions with
unit tests (`tests/`), a local runner reading uncommitted data, aggregate RESULTS.md + JSON.
Shared helpers in `common/evalkit.py` (spent-holdout guard, strict American odds, no-vig, push grading,
Brier/log loss/calibration, day-block bootstrap).

| ID | Sport / market | Verdict |
|---|---|---|
| XB1 | CBB FG/1H spread + total: cross-book consensus vs DK | REJECT (null) — `cbb_xbook/RESULTS.md` |
| K1 | MLB starter strikeouts projection | PASS vs naive baselines; FAILS vs DK closes (MK1) — `mlb_pitcher_k/RESULTS.md` |
| HB1 | MLB batter hits / total bases | PASS vs baselines (hits: pitcher term dropped); FAILS vs DK closes (MK1) — `mlb_batter_outs/RESULTS.md` |
| O1 | MLB pitcher outs | REJECT (2026 worse than baseline; calib slope 1.12) — `mlb_batter_outs/RESULTS.md` |
| MK1 | K1/HB1 vs DraftKings props, Sep 15-27 2026 | REJECT: DK log loss better in every market, ROI CIs <= 0 — `mlb_market_test/RESULTS.md` |
| NP1 | NFL rec/rush/pass yds, receptions | REJECT: locked P1 better MAE; both lose badly to DK — `nfl_props/RESULTS.md`, audit `nfl_props/NFL_LOCKED_P1_AUDIT.md` |
| TT1 | CBB team totals (DK implied + skew) | REJECT (RMSE CI crosses 0) — `cbb_team_totals/RESULTS.md` |
| NP2 | NFL prop over/under distribution on prop-eligible players | FIX VALIDATED (P(over) level right; beats P1 by 0.17 nats on DK pairs); edge vs DK REJECT — `nfl_props_np2/RESULTS.md` |
| MA1 | MLB K/hits/TB anchored on the DK line | REJECT (null; strikeout beta negative) — `mlb_market_anchor/RESULTS.md` |
| CFB | game lines on timestamped closes | BLOCKED: 68 timestamped games — `cfb_lines/BLOCKED.md` |

Run tests: `python -m unittest discover -s research/proj_challengers/tests -t .`

Forward capture design (draft, NOT enabled): `../proj_capture/DK_PROP_CAPTURE_DESIGN.md`.
