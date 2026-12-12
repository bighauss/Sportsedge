# PREREG: D1, NFL team totals and alternate lines from DK's own main lines (shadow, forward only)

Status: **PAPER / 0u / SHADOW, NOT ADOPTED.** This is research only. Nothing here is a validated play.

Owner go (user, Dec 12, 2026): "Go ahead with NFL team totals and alts". The NFL pricing scope is the full DK board. That go covers building and testing, **not adoption**.

Freeze: the commit that adds this file. `FREEZE_UTC` = 2026-12-12T18:00Z; only captures after it count.

## Model (frozen: `d1.py`, TRAIN_FINGERPRINT `33b63e2b…1c00`)

**Anchor:** the DK main home spread h and total T from the same capture. s = −h; home implied team total = (T + s) / 2, away = (T − s) / 2.

**Data:** TRAIN = nflverse games 2010–22 (REG + POST, closing spread_line and total_line, finals; 3,508 games).

**Pricing:** whole lines have their push mass removed and the rest renormalised.
- **Alt spread** (home line a): P(home margin > −a), from TRAIN games with spread_line within the bandwidth of s.
  - Games are mirrored to use both sides.
  - Margins are **not shifted**, so the mass at 3, 7 and 10 is kept.
  - Bandwidth ladder 1.0 / 1.5 / 2.0 / 3.0. With fewer than 150 neighbours the row is NO_MODEL.
- **Team total, main and alt** (line L): P(points > L), from TRAIN team-games with implied team total within the bandwidth.
  - Bandwidth ladder 0.75 / 1.0 / 1.5 / 2.0, minimum 150.
  - This is the "team totals inconsistent with game totals and spreads" check.
- **Alt total:** normal with SD 13.0, the incumbent runit constant. D1 claims nothing here.
  - On the 2023–25 holdout every empirical variant lost to that normal (log loss 0.6200–0.6208 vs 0.6189). That holdout was used for this choice.

**DK convention (as MC1):** Spread and Alternate Spread line = HOME line, with over_price = HOME and under_price = AWAY. Team totals carry the team abbreviation.

**Market:** the DK two-sided price, multiplicative no-vig. One-sided rows are refused (`ONE_SIDED_OR_INVALID_PRICE`).

**Gate**
- The capture sha matches the receipt.
- The receipt source is `dk_rendered_page`.
- Capture after the freeze.
- Capture ≤ file receipt < prediction < kickoff; kickoff comes from nflverse games.csv.
- A unique main spread and total per game.

## Development evidence (not counted)

**`results/d1_holdout_2023_25.json`:** synthetic lines around nflverse closes, 855 games, calibration only (no DK prices).

| Family | n | D1 log loss | Normal-reference log loss | mean p / hit |
|---|---:|---:|---:|---|
| Alt spread | 10,027 | 0.60869 | 0.61074 (SD 13.5) | 0.500 / 0.514 |
| Team total | 10,194 | 0.62763 | no incumbent | 0.510 / 0.522 |
| Alt total | 9,724 | normal is used instead | | |

Hit rates run about 1.3 points above mean p in 2023–25 (more home covers and more overs). That's drift, noted here and not corrected.

**`results/d1_exploratory_dk_20261206.json`:** DK Dec 6 afternoon and SNF captures, **only 4–5 games**, so it is mechanics only.

| Family | n | D1 log loss | DK log loss |
|---|---:|---:|---:|
| Alt spread | 210 | 0.287 | 0.302 |
| Team total | 11 | 0.692 | 0.713 |

All rungs of one game share a single outcome, so 4–5 games say nothing about an edge.

## Primary test (k = 1)

**Population:** every PRICED_SHADOW row in the alt-spread and team-total families (main and alt team totals), pushed before kickoff, from week-14 captures onward. Graded from ESPN or nflverse final scores; pushes are excluded.

**Metric:** mean log loss of D1 minus DK no-vig, rows pooled.

**Inference:** game-clustered bootstrap (clusters = games), 2,000 reps, seed 20261215, two-sided α = 0.05. D1 passes only if the upper 97.5% bound is below 0.

**Stopping:** stop at 60 distinct games, or after the Super Bowl, whichever comes first. Interim looks are reported but have no decision weight.

**Futility:** at 30 games, if the point estimate is worse than DK by more than 0.01, record FAILED.

**Secondary (descriptive):**
- per family;
- by DK probability band (< 0.2, 0.2–0.8, ≥ 0.8);
- alt totals against the normal reference;
- flat 1u paper return at the DK price where D1 − DK ≥ 0.03, with a game-clustered 95% interval.

## Not allowed

- Changing the bandwidths, MIN_N, TRAIN seasons or the alt-total rule.
- Substituting captures or backfilling.
- Using closing lines from after the capture.

A FAILED result retires D1 as frozen.

## Amendment A1 (Dec 12, 2026, before any counted row)

The supervisor reported that the alternate-line rungs will be carried in the N2 props window files, which have no `capture_utc` column.

**Code change:** row capture time is now `capture_utc` when present; otherwise it is `capture_time_ct` on the receipt's capture date, the same rule as the frozen N2 gate. If both are present they must agree to the minute (`CONTRADICTORY_CAPTURE_TIMES`).

**Input rule (runbook 4c):**
1. Use the newest meta-muse-ai `nfl_lines_<date>*` file created inside the window that holds alt or team-total rows plus main Spread and Total.
2. Otherwise use the window's N2 props capture (runbook step 1) if it holds them.
3. Never use a file from another window.

No model constant, bandwidth or test rule changed.
