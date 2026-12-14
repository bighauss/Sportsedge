# Five-sport model integration inventory: first pass

Scope: tracked code on the Control Center stack based on `3b9ab57`;
observed default-branch tip `b37cfd5` is separate. This traces executable
dependencies, not installed subscriptions or authenticated current feeds.
“Connected” means the named route consumes the data. It does not mean the
source is healthy today, the signal adds value, or the route is promoted.
CBB, NFL, PGA and MLB are first-pass pointers for their later deep audits.

| Sport, in owner order | Connected prediction/pricing and grade path | Separate or not yet established |
|---|---|---|
| CFB | [Native runner](../../models/cfb/cfb_run_it.py), [frozen model](../../models/cfb/sportsedge_cfb_model.py), [registry replay](../../sportsedge/control_center_cfb_worker.py), [two-source replay grader](../../sportsedge/control_center_cfb_grade.py) | [Pregame assembler](../../models/cfb/cfb_pregame_assembler.py) and [paper card](../../models/cfb/cfb_paper_card.py) are a second path with a separate source contract. Do not blend the two or make a third route. |
| CBB | [Native CBBD scores](../../models/cbb/cbbd_native_score_model.py), [paper card](../../models/cbb/cbbd_paper_card.py), [registry replay](../../sportsedge/control_center_cbb_worker.py), [replay settlement](../../sportsedge/control_center_cbb_grade.py) | [Shared possessions](../../models/cbb/cbb_shared_possessions.py), [Torvik pregame bridge](CBB_TORVIK_CBBD_PREGAME_BRIDGE.md) and first-half research are not evidence of one joint live distribution; audit exact paths next. |
| NFL | [R2 game route](../../models/nfl/runit_nfl.py), [registry worker](../../sportsedge/control_center_worker.py), [game settlement](../../sportsedge/control_center_nfl_grade.py) | [D2](../../research/nfl_drive_sim), [U1](../../research/nfl_usage_props), [prop grader](../../models/nfl/runit_prop_grade.py), [source inventory](../NFL_DATA_SOURCES.md). Existing separate outputs do not establish common joint probabilities. |
| PGA | [Tournament simulator](../../models/pga/tournament_sim.py), [pinned research replay](../../sportsedge/control_center_pga_intake.py), [normalized final candidate grader](../../sportsedge/control_center_pga_grade.py) | [Provider inventory](../PGA_DATA_SOURCES.md) and [forward evaluator](../../models/pga/forward_eval.py) do not establish current authenticated field skill or final leaderboard ingestion. |
| MLB | [Native stat model](../../models/mlb/sportsedge_mlb_model.py), [shared inning simulation](../../models/mlb/shared_inning_sim.py), [pinned replay](../../sportsedge/control_center_mlb_intake.py), [game-only settlement](../../sportsedge/control_center_mlb_grade.py) | Pitcher/batter participation and exact result crosswalk, separate unsupported families, calibration and real-data replay still need audit. |

The MLB/PGA [shared registry worker](../CONTROL_CENTER_RESEARCH_WORKER.md)
does not make either a canonical card. CBB/CFB remain explicitly held
at command ingress pending authorized replays. NBA and NHL are excluded.

## CFB end-to-end trace

| Input or component | Actual connection | What remains open |
|---|---|---|
| CFBD games/teams/venues | Exact schedule orientation, optional native game ID, prior completed-game denominators; CFBD neutral flag and venue roof/coordinates enter admission. Team metadata supplies any usable time zones/elevation. | Team/venue aliases require source crosswalk; no live feed check in this change. The native runner passes an empty custom venue-adjustment map, so custom venue HFA is not wired. |
| CFBD advanced offense/defense | Team averages set shrinkage anchors, with pace from plays per completed game. Regressed overall and pass/rush PPA, pass rate, success rate, explosiveness, finishing drives, field position and havoc feed score means in `matchup_points`. Offense field position and defense havoc enter; the reciprocal fields are not active terms. | Weighted league means and opponent/SOS adjustment beyond matchup and SP+ are candidates, not measured additions. A request for a historic season is not a contemporaneous snapshot. |
| CFBD SP+ | Relative offense and defense are centered from the field, tempo-adjusted and blended with matchup points only when both teams have ratings. | Massey is not consumed by this runner. SP+ snapshot timing and team coverage need authorized replay. Duplicate advanced or SP+ IDs distorted centering and could silently overwrite a row before this repair. |
| CFBD talent and returning PPA | Small early-season shifts to the regression prior, fading out by the model cutoff week; not a live per-player roster model. | No demonstrated coaching, transfer portal or recruiting-class adjustment beyond team talent/returning proxies. Do not assume returning production captures bowl departures. |
| CFBD team volume and player passing/rushing/receiving | Parsed into candidate usage inputs, but unpriced under the current prop policy. The dormant branch uses season volume and market-blind means; not calibrated player participation. | Separate player uncertainty/usage, late announcements, transfers and opt-outs need ID-bound data and validation. Props stay held. |
| Injury and QB | Native applies explicit manual OUT adjustments; missing/stale reviews are displayed. The [stricter PIT contract](CFB_SOURCE_PIT_CONTRACT.md) and assembler have separate starter/injury evidence checks. | Neither a missing review nor an empty list proves availability. Need typed starter status, source clocks, matched roster and historical coverage before measuring injury impact. Bowl opt-outs currently require authorized explicit evidence, not inference. |
| Rest, travel, weather | Native has travel and short-rest terms, but `cfb_run_it` sends an empty rest map. Live research runner has Open-Meteo/NWS; private worker consumes bound Open-Meteo originals only and holds unverifiable outdoor games. | NWS is not wired into the private worker. Rain/wind coefficients, coaching and rest require incremental tests. No observed in-game weather as pregame input. |
| DK market adapter | [CSV converter](../../models/cfb/cfb_dk_csv_intake.py) uses CFBD orientation and kickoff, maps the owner-scoped main/first-half markets, and does not import alt ladders or props. Frozen runner uses paired odds, produces separate model and market-adjusted results, then applies owner holds. | Explicit row clocks cannot exceed the board observation after this repair. Missing row clocks are still legacy research scope, not authenticated coverage. Need exact event × market × period × side × line census across capture, price and grade. |
| Distributions and joint simulation | Frozen scorer returns team means. Prices use separate Normal distributions with fixed widths; first half uses a fixed share. [Push challenger](../../models/cfb/cfb_push_challenger.py) is a labelled sidecar. | There is no drive/possession engine in the traced CFB path. Current widths cannot be exact marginals of one score pair: Var(margin)+Var(total)=465.25 vs 2×(Var(home)+Var(away))=484. Require mass conservation, monotonic alternate ladders, regression on exact pushes, and shared full-game/period distributions before interpreting correlations. |
| Settlement and evaluation | Private replay checks CFBD and ESPN event/team orientation and agreeing final/first-half scores; grading is game-market-only. | Authentic historical captures, player stat settlement, corrected-result revisions and authorized live provenance remain open. No synthetic result goes into model evaluation. |

## Repair and validation order

1. Bind input clocks and identities before trying to improve fit. Reuse
   the existing PIT assembler and source contract wherever semantics match.
   No silent fallback from missing players, repeated games or contradictory
   snapshots. Compare on the same admitted game and market denominator.
2. Reuse [baseline forecasts](../../models/cfb/cfb_baselines.py), a simple
   prior-only score baseline and the [totals preregistration](../../research/cfb_bias/PREREG_CFB_TOTALS_FIX.md).
   The existing bias report is diagnostic, not independent confirmation.
   First resolve the prereg wording: scaling both team means proportionally
   changes nonzero margin. A candidate that preserves margin must instead
   assign means from revised total and unchanged margin. Do not silently
   reinterpret or refit the registered test.
3. Walk forward using genuinely retained pre-freeze sources. Compare
   baseline and one feature block at a time (opponent adjustment, roster,
   context, distribution) on identical fixtures, with a separate untouched
   season/time holdout. Report score MAE and bias, probability Brier/log loss
   and calibration with game/week clustering, held-market coverage and
   explicit push rules. Use DK only as an independently matched benchmark,
   not to construct supposedly independent forecasts. If data provenance
   fails, report the block rather than claim a performance change.
4. Before promotion, prove one score distribution preserves team score,
   margin, total and period consistency, grade exact lines, and require
   independent review and owner gates. Missing live sources or improvement
   evidence means the new component stays a challenger.
