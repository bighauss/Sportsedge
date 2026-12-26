# PREREG WL2: corrected workload prop model vs DraftKings two-sided props, forward test (PAPER / 0u)

Written 2026-12-26 ~00:55 UTC. At this commit, no WL2 model probability exists for any forward (2026 Week 16+) prop, and the WL2 author has not opened any Week 16+ DraftKings capture.

## Why WL2
WL1 (`research/nfl_props_wl1/`, record unchanged) failed against DK, and a second frozen test on the Week 13–15 captures failed too. Known defects, which WL2 fixes:
1. **QB volume.** Pass attempts were split by each QB's historical share, so a new or returning starter got a fraction of a game. WL2 gives the whole QB-role pool (attempts and QB carries) to the designated starter.
2. **Lost volume.** Players absent from the last 3 games (season-long outs) dropped out of the roster proxy, and their historical share went to an unallocated residual. WL2 hands that residual to active players of the same role, keeping `allocate`'s conservation (players + residual = team totals).
3. **Dispersion and mean bias.** Fixed CV normals for yards and Poisson for counts were not fitted. WL2 fits per-market dispersion (negative binomial for counts, gamma for yards) and a per-market mean bias factor, **only on nflverse player box scores of the 2023, 2024 and 2025 regular seasons**. No DraftKings data is used in any fit.

## Two-stage freeze (disclosed)
LA@SEA (Week 16) kicks off 2026-12-26 01:15 UTC, minutes after this plan was written. The test definition is frozen here. The model code and `params.json` are frozen in a later commit (the **freeze commit**), which records the sha256 of `params.json`.
- **Eligible games:** 2026 regular-season games from Week 16 through Week 18 whose kickoff is **after the freeze commit time**. If the freeze commit lands after LA@SEA kicks off, LA@SEA is excluded.
- Nothing in the model or params may change after the freeze commit. A crash fix that changes no probability must be committed and disclosed; any other change voids the forward test.

## Data
- **Prices:** future DraftKings two-sided player props, captured pregame by the owner's permitted routes (screenshot-built CSVs in the existing `nfl_props_*.csv` format, or the `dk_raw_LOCAL.json` / `props_priced_LOCAL.json` files in the scratchpad). Price files stay private (`*_LOCAL*`) and are never committed.
- **One capture per prop:** a prop is (game, player, market). Use the last capture taken before kickoff. Captures after kickoff are rejected and counted.
- **Market probability:** DK proportional no-vig Over probability from the two prices of that capture.
- **Outcome:** nflverse `stats_player_week_2026.csv` (sha256 pinned at grading). Over wins iff actual > line. A push (actual = line) or a player who did not play is excluded and counted.
- **Model inputs:** nflverse `stats_player_week_<season>.csv`, same season, weeks strictly before the target week. Starter QB from the pregame designation (depth chart / owner's game-day input), recorded with its timestamp before kickoff.

## Markets
- **Primary set:** Receptions, Receiving Yards, Rushing Yards, Rush + Rec Yards.
- **Secondary set (descriptive):** Passing Yards, Pass Attempts, Completions, Passing TDs.
- Out of scope: Anytime TD, 1H markets, game markets.

## Model
`research/nfl_props_wl2/model.py` at the freeze commit, default variant `BASE` (point-in-time). The variant `GT`, which scales team volume by the nflverse schedule spread/total, is **NOT point-in-time** (those are near-closing lines) and is reported as secondary only.

## Test
- **Blend:** p = 0.25·model + 0.75·DK no-vig (not tuned).
- **Primary statistic:** Δ = mean log loss(blend) − mean log loss(DK no-vig) over eligible primary-set props.
- **Interval:** game-clustered bootstrap, 10,000 resamples of games, seed 20261226, 95% percentile interval.
- **PASS iff the upper bound < 0 and n ≥ 300 unique props.** If fewer than 300 eligible primary props exist when the season's last regular-season game is graded, the result is **INCONCLUSIVE**, not PASS, whatever the interval.
- **Secondary (descriptive only):** QB-market Δ log loss with the same bootstrap; model-only Δ log loss and Δ Brier; per-market Δ; variant `GT`.
- No interim looks that change anything. Running totals may be printed but the verdict is only read at the end.

## Burned data
`nfl_prop_rows.json` (Weeks 12–13) and the Week 13–15 captures were used by WL1 and by the second frozen test. WL2 may use them for diagnosis only. Every number on them is labeled **DIAGNOSTIC**, not evidence.

## Use
PAPER / 0u. A PASS would show the blend added information beyond DK on these props; it is not a betting certification, and no card, weight or promotion change follows from it without separate signed review (RISK_POLICY.md, Issue #10).
