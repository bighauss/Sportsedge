# CBB-BO1: early-season non-conference blowout correction. PAPER / 0u, research only, NOT adopted

The owner gave the go for build + backtest on Dec 12, 2026. Adoption requires this preregistered forward test, beating both the incumbent and DK. Frozen engine `sportsedge_v5.py` is untouched, and nothing here is a play.

## What was found (Torvik `super_sked` pre-game projections vs finals, D1, seasons 2022–2026)

In **Nov–Dec non-conference** games where Torvik's projected margin is at least 15, the favourite beats the projection every season:

| season | games | favourite beats projection by |
|---|---|---|
| 2022 | 179 | +8.6 |
| 2023 | 231 | +5.5 |
| 2024 | 322 | +6.6 |
| 2025 | 400 | +5.6 |
| 2026 | 595 | +3.9 |

Standard errors are 0.5–1.0. In Nov–Dec **conference** games (56 games over 5 seasons) there is no such effect. From January on, the sign is near zero or negative.

## Rule (frozen)

For non-conference games played in Nov or Dec with |projected margin| ≥ `CUT` = 15, the favourite's projected margin is increased by `DELTA` = **6.294**. All other games are unchanged.

`DELTA` is the TRAIN mean over seasons 2022–2025 (1,132 games). See `results/bo1_fit_train2022_25_hold2026.json` and `fit_bo1.py`; input file sha256s are recorded in that JSON.

## Holdout (season 2026, 595 qualifying games)

- Margin RMSE: 13.43 raw vs **13.06 BO1**, so the correction helps.
- A totals term (TAU −6.37, fitted the same way) **failed** the holdout: total RMSE 16.97 → 18.23. It is retired.
- That retirement was decided after seeing the holdout, which is disclosed here. BO1 is margin-only.

## Exploratory vs DK (not counted)

**Clean, point-in-time, Dec 5–6** (Torvik snapshot with a pre-tip receipt, DK morning spreads; 15 qualifying games):

| model | log loss |
|---|---|
| raw | 0.785 |
| BO1 | 0.765 |
| DK no-vig | **0.696** |

DK is better.

**Torvik 2027 `super_sked` past-game projections, Dec 4–11** (37 games):
- raw 1.03, BO1 0.83, DK 0.694;
- DK's favourite line averaged 26.3 against Torvik's 19.2.

DK already prices bigger blowouts than BO1 does. Those past-game projections may not be pregame: raw Torvik "beat" DK by 0.064 log loss over 249 games, which is implausible. They are not used for any decision.

**Prior:** BO1 repairs our projection, but DK appears to price the effect already, so a market edge is not expected.

## Forward test (frozen before any counted row)

Inputs are point-in-time only:
- daily Torvik snapshot with `pre_tip` true (CBB daily job, section A);
- `cbb_lines_<D>_morning.csv` with a meta-muse-ai hash comment on #687 before the first tip (`COMMENT_RECEIPT_BEFORE_CUTOFF`);
- ESPN finals, including `conferenceCompetition` and `neutralSite`.

`bo1_forward.py` excludes every non-qualifying game, pushes, and the owner pricing exclusions (Tennessee; Illinois college teams).

**Primary test:**
- Mean log loss on DK main spread (home side) for qualifying games with counted receipts.
- Two comparisons, both required: BO1 − raw < 0 **and** BO1 − DK no-vig < 0.
- Game-level bootstrap, 10,000 reps, seed 20261216, one-sided α = 0.025 each (Bonferroni over 2).

**Window:** slates Dec 13–31, 2026, the only days the rule applies this season.
- Expected n is about 40–80; the test is underpowered by design and reported as such.
- If it is inconclusive, the same frozen constants continue for Nov 1 – Dec 31, 2027 slates.
- There is no re-fit and no change to `CUT`, `DELTA` or `SD_MARGIN` (12.5, the incumbent `cbb_pricing` value).

**Failure:** if BO1 loses to DK at the final read, BO1 is retired as a market challenger. It may still be proposed as a non-pricing guard.

## Files
- `fit_bo1.py`: TRAIN/HOLD fit.
- `bo1_forward.py`: per-date scorer. The public output omits DK probabilities. A `*.LOCAL_with_market.json` twin keeps them for the bootstrap; it stays local and is never committed.
- `test_bo1.py`: 4 synthetic checks; needs `TORVIK_FORWARD_DIR`.
- `results/bo1_fit_train2022_25_hold2026.json`

Raw Torvik and DK files stay local.

## Amendment R1 (Dec 19, 2026, owner go "Do what you recommend"; input-side only, prospective)
- Defect: on neutral-site games ESPN sometimes swaps the home/away labels between the pregame slate and the finals (Dec 5 event 401929280; Dec 12 event 401920897, Villanova–Wisconsin). The DK capture keeps the pregame orientation, so the frozen scorer finds no matching final and drops the game. The drop does not depend on the result.
- Repair: before scoring, `research/cbb_daily/frozen_inputs.py reorient-finals` restores the pregame labels on events that are neutral-site in both the slate and the finals and have the same two teams. Only `homeAway` moves; each team keeps its own score and linescores. A swap at a non-neutral venue is not repaired and stays dropped.
- The scorer code, constants, fit, window and decision rule are unchanged; the pinned sha256 still holds.
- Applies to slates from 2026-12-19 on. Slates already graded keep their original grade (no regrade after outcomes were seen).
