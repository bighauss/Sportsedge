# CBB audit, Dec 21 2026: second half, player props, SGP (PAPER / 0u)

Extends `AUDIT.md`, item 5 of its remaining work. Verified on main `1ffb12a`. No DK price, player
name or provider row is published here. The private Dec 21 run output and board were read locally
only. That board has FG and 1H rows only, so no 2H, prop or SGP quote could be checked against DK.

## Bottom line
- **Second half.** The card shows only regulation-2H expected scores (`cbbd_half_evidence.py`), with
  no probabilities. The C2H challenger (`models/cbb/cbb_c2h.py`) has consistent math, but it is not
  wired to the card and has 0 graded forward rows.
- **Player props.** CP1 (`research/cbb_player_props/`) is point in time and calibrated on CBBD history
  only. DK comparison is `NO_DATA`, grading is `NO_GRADER`, and capture is `NO_PRICE`. One
  point-in-time boundary defect is fixed in this PR. The card shows unpriced conditional means only.
- **SGP.** No code multiplies correlated legs as independent. The shared SGP pricer is
  joint-scenario only. CBB has no joint model wired, so SGP stays `BLOCK`.
- Nothing here changes the frozen full-game model, `cbb_pricing.DEFAULT_CONFIG`, C1H or C2H fits.

## Findings

| # | Defect | Severity | Evidence | Status |
|---|---|---|---|---|
| P1 | CP1 compared timestamps as strings. With CBBD's `...T23:00:00.000Z` tips, a game tipping **exactly at** `--cutoff-utc` entered the history ('.' sorts before 'Z'). A capture observed 0.5 s after `--freeze-utc` (capture.py writes microseconds) was admitted. Offset-form cutoffs were compared wrongly. | Medium (point-in-time boundary) | `test_cutoff_is_strict_for_provider_millisecond_tips` and `test_freeze_rejects_file_observed_after_freeze_by_subsecond` failed on main | **Fixed here**: `cbb_props.utc()` parses instants; `load` and `cp1_cli.engine_before` compare datetimes |
| C1 | The card's market-coverage inventory drops 2H, player-prop and SGP families when the board has none. `missing_families` covers only FG/1H (`SCOPE_FAMILIES`), so on Dec 21 these families did not appear at all. `docs/SPORTSEDGE_OPERATING_STANDARD.md` requires them listed as `NO_MODEL`/`NO_PRICE`. | Medium (coverage honesty) | `board_coverage` + `missing_families` on a FG+1H board return no 2H/prop/SGP row; Dec 21 card coverage table | **Open, not edited**: the fix site `models/cbb/cbb_run_it.py` is touched by open draft PR #780; coordinate there |
| C2 | The same coverage table labels 1H rows `PERIOD_NOT_IMPLEMENTED` and says "First-half pricing ... not implemented in this runner", while C1H prices those rows on the card. | Low (label) | Dec 21 card, coverage section vs C1H section | **Open**, same file and overlap as C1 |
| S1 | The card's correlation caps (`cbb_lane_caps`) key on `SIDE` vs `PTS`. Home spread, home team-total over and game over can all be ranked for one game (max 3). Under the card normal (SD 12.5 / 17 / 17/√2) the home-cover vs home-TT-over correlation is about 0.5. Nothing multiplies these as a parlay, but a user building an SGP from the card would hold correlated legs. | Medium (exposure) | `cbb_run_it.py` `cbb_cluster` | **Open**: a cap-rule change needs an owner decision |
| H1 | Run-it 2H expected scores apply the total-points share (0.520) to both teams. So the implied 2H margin = 0.52 × FG margin. C2H's fit (Torvik 2025-26, a different source) puts 2H margin share at 0.452 and total share at 0.529. | Low (unpriced research) | `project_second_halves` → `project_first_halves`; `research/cbb_second_half/README.md` | **Open (method)**: not confirmed on CBBD data |
| H2 | Run-it 2H is regulation-only. On Dec 21 the 1H share (0.4727) plus the 2H share (0.5199) = 0.9927 of final points, about 1 pt short at a 145 total. C2H assumes DK settles 2H incl. OT (`OT_INCLUDED_ASSUMED`, not verified). | Low | Dec 21 `half_research.json`, `second_half_research.json` | Labeled `REGULATION_SECOND_HALF_ONLY`; open until the DK rule is documented |
| H3 | C2H HT/FT puts 3.0% on a full-time draw at pick'em, but its 2H fit includes OT, so the full game cannot tie | Low | `combo_prob(..., "HT_FT", "x/TIE")` sum at spread 0 | Labeled `FT_DRAW_REGULATION_ASSUMED`; speculative until the DK HT/FT rule is known |
| H4 | C2H winning-margin bands spread the tie mass proportionally rather than onto small OT margins | Low | `combo_prob` `WIN_MARGIN` | Labeled `TIE_MASS_RENORMALISED`; speculative |
| H5 | C2H (and C1H) take the first FG spread/total row as the anchor. Conflicting duplicates are not detected. | Low | `price()` `setdefault` | Addressed by open draft PR #780 (`FG_ANCHOR_CONFLICT`), not merged |
| H6 | C2H holdout 2H margin mean residual is −1.97 (Torvik over-projects home margin late season). SDs around a Torvik expectation are wider than needed around a DK anchor. | Known limit | C2H README | Forward test decides; no refit allowed |
| P2 | CP1 silently uses league pace when the opponent name does not match (opponent id −1). The row still says `PROJECTED`. | Low | `cp1_cli.price_rows` | Open; speculative impact |
| P3 | No recency or availability gate. On Dec 21, 27 of 1,127 card conditional-mean candidates last played more than 14 days before the freeze (0 > 30 days). | Low | Dec 21 `conditional_player_means_research.json` (counts only) | Recency gate added Dec 21 for the card's conditional-mean rows only (not CP1, which has no recency check): older than 14 days → `NO_MODEL_STALE_PLAYER_LAST_PLAYED_OVER_14D` (fail closed). The gate cannot tell a player absence from a long team break. Availability (injury/lineup) still unknown |
| P4 | Card conditional-mean minutes are not OT-normalised (CP1 normalises to 40) | Low | `historical_baselines` | Open; unpriced research only |
| P5 | CP1 known calibration gaps: scoring means run 2–4% low; points PIT is not uniform (14.6% in the lowest decile); double-double is under-predicted | Known limit | `holdout_report.json`, CP1 README | Forward test pending; `NO_GRADER` |

### Checked and found working
- **C2H shares.** 1H + 2H shares sum to 1.0000 for margin and total, so 2H = FG − 1H in the mean.
- **C2H SDs.** The implied FG SDs (margin 13.40, total 17.58) match the README holdout.
- **C2H team-total SD.** 8.012 against 7.991 implied by the margin/total SDs with zero covariance.
- **Whole lines push** for 2H spread, total and team total. The 2H ML pushes on a tied half and is labeled.
- **Joint combos.** Win both halves, cover both halves, highest-scoring half and HT/FT use the fitted
  1H-2H correlations (rho_m −0.043, rho_t +0.141) and are Monte-Carlo checked in tests. None is a
  product of marginals.
- **Combo baseline.** Combos are not scored against DK unless the full outcome group is posted
  (`VIG_INCLUSIVE_PARTIAL_GROUP`).
- **No fabricated inputs.** C2H prices only with DK's own FG spread and total on the same board
  (`NO_FG_ANCHOR` otherwise). CP1 needs a supplied line and emits probabilities only. Card 2H and
  prop sections carry no price.
- **Card player-history point-in-time guards.** Source observed < as-of, tip < observation, and
  latest participation < freeze. DNP and missing stats are rejected, never zeroed. Duplicate team
  boxes are quarantined.
- **CP1 double-double simulation.** The conditional NB size algebra
  `rc = (1 + 1/k) / (1/r − 1/k)` keeps each marginal's fitted r.
- **SGP pricer.** `sportsedge/markets/allmarkets_research.price_sgp` counts joint winning scenarios. It
  requires an exact DK SGP receipt with a leg fingerprint, and blocks pushes and stale or future quotes.
- **SGP labels.** `slate_orchestrator` refuses to substitute straight-leg EVs for an SGP.
  `cbb_shared_possessions` labels SGP `NO_VALIDATED_JOINT_AND_ORIGINAL_BOOK_PRICE`.

## Market coverage (Dec 21 board: 46 games, FG and 1H rows only)

| Family | Card state | Reason |
|---|---|---|
| 2H spread / total / team totals / ML | NO_PRICE on card | C2H challenger exists but is not wired; no DK 2H rows captured (`NOT_SUPPLIED`); card shows regulation-2H expected scores only |
| 2H combos (win both halves, cover both halves, highest-scoring half, HT/FT, winning margin) | NO_PRICE on card | C2H only; needs DK combo rows; HT/FT and margin carry labeled settlement assumptions |
| Race to X | NO_MODEL | `NO_MODEL_NO_POSSESSION_DATA` |
| Player points / rebounds / assists / 3PM / steals / blocks / turnovers / PRA / P+R / P+A / R+A / S+B / double- and triple-double | NO_PRICE on card | CP1 CLI projects them; DK comparison `NO_DATA`; no DK prop capture route; no grader (`NO_GRADER`); card shows unpriced conditional means only |
| 1H player props, first basket, FG made, FT made | NO_MODEL | CBBD boxes are full-game only; no play-by-play order |
| SGP (any CBB) | NO_MODEL | No validated joint CBB model on the card; shared pricer needs an exact DK SGP receipt (`EXACT_DK_SGP_PRICE_RECEIPT_REQUIRED`) |

The card does not list these families itself when they are absent from the board (C1).

## Component ratings (out of 100, evidence-weighted)

| Component | Rating | Why |
|---|---:|---|
| Second half | 35 | C2H math consistent and fit pinned by hash; not on the card; 0 forward rows; OT rule unverified; holdout margin bias −1.97; card 2H is mean-only and regulation-only (H1, H2) |
| Player props | 30 | Point-in-time engine, boundary fixed (P1), count markets near-calibrated; points tail misfit, double-double under-predicted, no DK data, no grader, no price capture, not on the card |
| SGP | 20 | Safe: no independence multiplication anywhere, joint-scenario pricer fails closed. No CBB joint capability; card caps allow correlated same-game plays (S1) |

## Tests

`python -m pytest -q models/cbb research/cbb_second_half research/cbb_player_props tools` on this branch:
794 passed, 285 subtests passed (research/cbb_second_half has no tests). The two new CP1 tests fail
on main `1ffb12a` and pass here.

Not run: any live provider call, any DK 2H, prop or SGP quote (none captured), and the C2H/CP1
forward tests (no graded rows exist).
