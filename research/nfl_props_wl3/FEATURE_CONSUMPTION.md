# NFL advanced features: collected vs consumed (audit 2026-12-26, PAPER / 0u)

Branch `local/nfl-wl3-20261226` (from `local/nfl-props-wl2-20261226`, which includes the #834–#836 integration). Read-only audit. Nothing was wired into the official engine. R2 weights stay frozen through Week 18.

## The paths audited
- **Official path:** `models/nfl/runit_nfl.py`. It imports only `runit_ledger`, `v22_configs`, `owner_price_scope` and the R2 game model `models/nfl/game_model_r2/nfl_game_model.py`. R2 is a weighted ridge on team **points**, with HFA/neutral, QB change, rest difference and weather terms (`R2_CFG`: `use_qb`, `use_rest`, `use_weather`). The validated card uses model weight 0, so it is DK no-vig only. The experimental card uses weight 0.25.
- **Research bridge:** `models/nfl/bridge_engine.py` / `tools/run_it_bridge_main.py`. It runs the D2 drive simulator (`research/nfl_drive_sim/drive_sim.py`) and the U1 usage props (`research/nfl_usage_props/usage_props.py`). It never imports `runit_nfl.py`.
- **#835 unified Monte Carlo:** `research/nfl_usage_props/shared_joint_ledger.py`. It shares D2 game draws with QB, receiving and TD allocations. Its consumer is `research/nfl_player_check/joint.py`, which adds timestamped availability. Research only, with no card.
- **Props challengers:** WL2 (frozen) and WL3 (`research/nfl_props_wl3/`). Box scores only.

## Consumption table
"R2 reads" means the forecast that `runit_nfl.py` produces actually uses the value at projection time.

| Feed | Collected / derived in repo | R2 reads (official) | D2 / U1 / #835 MC (research) | WL3 | Evidence so far |
|---|---|---|---|---|---|
| Points, HFA, neutral site | nflverse `games.csv` | **Yes** | D2: drive results | – | Base of R2 |
| QB change (listed starter vs 8-game modal) | `games.csv` QB ids; `slate_inputs_from_history` fills it | **Yes** | #835: starter allocation | Starter gets the whole attempt pool | `nfl_margin_challengers`: an extra QB term did not help (MAE 10.40 → 10.40) |
| QB value (EPA per pass play) | `models/nfl/qb_injury_feed.py` (`qb_value`, `to_runner_adjustments`) | **Only if an operator passes `--adjustments`**; no provider is wired | No | No | Unvalidated; non-QB adjustment 0 |
| Rest difference | `games.csv` `away_rest`/`home_rest`, filled for the slate | **Yes** | No | No | In R2 since PR #601 |
| Weather (wind, temp), roof | `games.csv` (observed, post-game); `research/nfl_weather_flag` (label only); `research/nfl_venues` | **Partly.** Roof is filled (indoor flag). Wind and temp are read only from the board. `slate_inputs_from_history` does not fill them, so forward they default to "no weather" (noted per game). The fit still uses observed weather. | No | No | `research/nfl_weather_terms`: no gain even with observed weather (wind ≥ 15 mph −0.013 [−0.701, +0.758]); `nfl_totals`: ~0.03 MAE |
| Team EPA ratings | `models/nfl/epa_ridge_pit.py`, `epa_from_public_archive.py`, `score_walkforward_pit.py`, `feature_snapshot_bridge_pit.py`; private challenger `epa_shadow.py` | **No** (`epa_shadow` runs beside the ledger and releases no card) | No | No | `nfl_margin_challengers` C (EPA ridge): MAE 10.56 vs points ridge 10.40; `epa_shadow` tested on a synthetic archive only |
| Success rate / early-down SR | `nfl_pbp_features` (branch `local/nfl-pbp-features-20261226`, not on this branch) | **No** | No | No | pbp v1 EDSR 2025: +0.022 [−0.079, +0.122]; **pbp v2 S1** 2026 W1–15: +0.022 [−0.028, +0.071], Holm p 0.76. Not adopted |
| PROE | same | **No** | No | No | v1 2025: −0.006 [−0.034, +0.021]. Not adopted |
| Explosive plays | same | **No** | No | No | v1 EXPL −0.053 [−0.159, +0.053]; v2 S2 composite +0.007 [−0.061, +0.076]. Not adopted |
| Red zone | same; U1 reads pbp red-zone carries/targets (`rz_car`, `rz_tgt`) for TD props; `team_split_pit_contract.py` (contract only) | **No** | U1: **yes** (TD props) | No | v1 RZ −0.023 [−0.108, +0.064]. Not adopted |
| CPOE | column `passing_cpoe` in nflverse `stats_player_week` | **No** | No | No | No consumer anywhere |
| Pressure / sacks | `sacks_suffered` in box scores; PFR advstats (`NO_CONSUMER`); frozen `exp1_workload` pbp | **No** | D2 / opportunity trace counts sack plays inside drives | No | Never tested as a feature |
| OL / DL quality | No feed (PFF needs a licence: `qb_efficiency_pit_contract.py` is a contract only) | **No** | No | No | Personnel / OL continuity (Grok, 823 games) made team-score error worse (+0.05 to +0.15) |
| Injuries / inactives (non-QB) | `research/nfl_injury_snapshot` (nflverse injuries capture), `research/nfl_injury_sleeper` (host not allowed), `qb_injury_feed` | **No** | #835 `joint.py`: inactive ids from a snapshot | `--outs` from a pregame inactive list only | **Largest effect seen in props:** WL3 DIAGNOSTIC model − DK +0.021 with oracle outs vs +0.055 without; 2026 holdout means 29.2 vs 25.3 for played players |
| Snaps | nflverse `snap_counts` via warehouse | **No** | U1 reads `snap_counts` (snap trend) | No | `nfl_player_check` replay: snap trend adds ~nothing (2026 targets +0.001 [−0.005, +0.006], carries −0.008 [−0.016, +0.001]) |
| Routes | No source in repo (NGS has no routes; FTN charting `NO_CONSUMER`) | **No** | No | No | – |
| Next Gen Stats | `research/nfl_challengers/n2_ngs` (frozen, can't run here) | **No** | No | No | No forward test |
| Travel / time zone | `research/nfl_venues` (lat/lon), `situational_asof_pit.py` (evidence gate only) | **No** | No | No | Never tested |
| Coaching | Coach names in `games.csv` | **No** | No | No | Never tested |
| Game script | WL2 `GT` variant (spread/total, **not point-in-time**) | **No** | D2: lead/trail drive states (±9 points, second half) | Opponent-allowed volume factor only | WL2 GT changed burned-row results by < 0.001 |
| Team volume / workload shares (props) | WL2, WL3, U1, `nfl_player_check` | n/a (R2 has no props) | U1 / #835 allocations | **Yes** | WL3 vs WL2 2026 W1–15 box-score holdout: receiving + rushing Δ log loss −0.027 [−0.039, −0.015]. DK burned rows: blend −0.0014 [−0.0048, +0.0020] |

## Findings
1. **The official forecast uses only points, HFA/neutral, the QB-change flag, rest and roof.** Every advanced feed above (EPA, SR, CPOE, PROE, explosives, pressure, red zone, OL/DL, non-QB injuries, snaps, routes, travel, coaching, script) is collected or derivable but **not read by `runit_nfl.py`**. The one exception is a manual `--adjustments` file, for example from `qb_injury_feed`.
2. **Weather is fit but not applied.** R2 learns wind and temp terms from observed weather. At projection time it gets them only if the board carries them. Otherwise it projects every game as calm and mild, and notes the default. Tonight's evidence says the terms add nothing, so the gap costs little. It is still a train/serve mismatch. Fixing it means filling a forecast or turning `use_weather` off, and either is a model change. Not done: weights are frozen through Week 18.
3. **Nothing tested tonight qualifies for wiring.** The pbp v1 families and the v2 specs S1/S2 all have CIs that span 0 and were not adopted. Personnel and snap trend do not help.

## Wiring candidates (for preregistered tests after Week 18; not wired)
| Candidate | Why | Evidence now | What would justify it |
|---|---|---|---|
| Pregame inactive list → props (`--outs`) | Largest measured effect on props | DIAGNOSTIC only (burned rows); box-score holdout | Forward test with outs recorded before kickoff (already allowed by the WL2/WL3 prereg) |
| WL3 volume / shares in U1 or the #835 allocations | Box-score accuracy gain over WL2 on 2026 | Holdout only; no DK gain shown | WL3 forward PASS (with Holm) |
| Early-down SR, margin only (pbp v2 S1) | Points the right way in dev, 2025 and 2026 (~+0.02 points) | Not significant | New multi-season prospective, margin-only prereg |
| Weather train/serve consistency in R2 | Removes a mismatch | Terms add nothing | Model-change review after Week 18 (`use_weather` off, or a forecast feed) |

Not candidates on current evidence: EPA ridge, PROE, explosives, red-zone team terms, personnel / OL continuity, snap trend. Untested (no evidence either way): CPOE, pressure/sacks, travel, coaching.
