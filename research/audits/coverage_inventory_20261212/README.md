# Projection and simulation coverage inventory: CBB, CFB, NFL, MLB, PGA (Dec 12 2026)

PAPER / 0u. Nothing here is a validated play. Validated edges: **0**.

This inventory lists every market family DraftKings offered in the Dec 5–11 captures. For each family it records:

* the owner pricing scope;
* whether the repo has a model **projection**;
* whether the repo has a **simulation** (a Monte Carlo that draws joint outcomes);
* the forward-test state.

Families the repo does not cover are kept and marked `NO_MODEL`, `NO_DATA` or `NO_PRICE`, not dropped.

"Rows" are the counts of DK capture rows by market label, from the 19 captures dated Dec 6 to Dec 11. That count comes from a local tabulation; raw captures are not committed. Rows show only what DK offered. They do not mean a family was priced.

Status codes:

| Code | Meaning |
|---|---|
| PROJ+SIM | Projection exists, and a joint simulation exists for the family. |
| PROJ | Closed-form projection only (normal or empirical distribution); no simulation. |
| SIM-RESEARCH | Simulation code exists but is not wired to a card or forward test. |
| NO_MODEL | No projection in the repo. |
| NO_DATA | A model exists but its required inputs are unavailable under free-data rules. |
| OUT_OF_SCOPE | Owner ruling: not priced (still captured). |

## CBB

Owner scope: FG and 1H spread, total and team total are priced. ML is priced only inside −179…+199. Props and alts are not priced.

| Family | Rows | Scope | Status | Code path | Forward test |
|---|---:|---|---|---|---|
| FG Spread | 448 | priced | PROJ | `cbbd_native_score_model` + `cbb_pricing` (normal, sd_margin 12.5) | Torvik pace forward (arms A/B vs DK); CBB-R1 proposed |
| FG Total | 438 | priced | PROJ | same (sd_total 17) | Torvik pace forward, Dec 6 graded |
| FG Moneyline | 409 | priced in band | PROJ, market-anchored | `cbb_pricing.market_anchored_ml`; band from `e79ed5f2` | EV is labelled MARKET_ANCHORED, so it is not an independent estimate |
| FG Team Total | 876 | priced | PROJ | `cbb_pricing.price_ladders`; team SD = 17 × 0.707 | Audit: realized factor is 0.597 (CBB-R1) |
| 1H Spread / Total / Team Total | 402 / 402 / 428 | priced (owner) | NO_MODEL in the card path | `board_quotes` refuses `UNSUPPORTED_PERIOD`; `cbb_shared_possessions.simulate` is SIM-RESEARCH | 1H is a **held item**; the 1H share of 0.474 is measured (n 1,941) |
| 1H Moneyline | 396 | not in owner list | NO_MODEL | — | — |
| Alt Spread / Alt Total / Alt TT | 3,168 / 3,168 / 1,696 | OUT_OF_SCOPE | refused `OWNER_RULE_NO_CBB_ALTS` (`2c036622`) | ladder code kept for its tests | — |
| Player props (Points, Rebounds, Assists, Threes, combos) | ≈3,230 | OUT_OF_SCOPE | PROJ exists (task 10 props engine) | pricing stopped in the daily job | grading of pre-Dec-12 slates allowed |

## CFB

Owner scope: the same as CBB. The frozen engine `sportsedge_cfb_model.py` (sha pin `1f24cf1a…`) is unchanged.

| Family | Rows | Scope | Status | Code path | Forward test |
|---|---:|---|---|---|---|
| FG Spread | 64 | priced | PROJ | `price_game`, SD_MARGIN 15.5 (normal) | Audit: measured SD 15.29 |
| FG Total | 64 | priced | PROJ | SD_TOTAL 15.0 | CFB-R1 proposes 15.8 (measured 15.78) |
| FG Moneyline | 64 | priced in band | PROJ | `cfb_run_it.apply_owner_price_scope` (`e79ed5f2`) | — |
| FG Team Total | 40 | priced | PROJ | SD_TT 11.0 | measured 10.99 |
| 1H Spread / 1H Total | 15 / 15 | priced | PROJ | H1_SHARE 0.5, SD_1H | not forward-tested |
| 1H Team Total | 0 captured | priced (owner) | NO_MODEL + NO_PRICE | — | DK offered none in these captures |
| 1H Moneyline | 15 | not in owner list | NO_MODEL | — | — |
| Alt Spread / Alt Total / Alt TT | 242 / 252 / 40 | OUT_OF_SCOPE | never priced (no alt path exists) | — | — |
| Player props (yardage, TD scorer, attempts) | ≈590 | OUT_OF_SCOPE | refused `OWNER_RULE_NO_CFB_PROPS` (`e79ed5f2`) | prop code kept behind `PRICE_CFB_PROPS` | — |

## NFL

The owner CBB/CFB scope does not cover the NFL; no NFL pricing scope has been relayed.

| Family | Rows | Status | Code path | Forward test |
|---|---:|---|---|---|
| Spread / Total / Moneyline | 66 each | PROJ + SIM-RESEARCH | `runit_nfl` (normal, SD_MARGIN 13.5, SD_TOTAL 13.0); `nfl_dfs/markets.py` from `showdown_mc` | NFL-R1 proposes SD_MARGIN 12.75 (measured) |
| 1H Spread / Total / ML | 29 each | PROJ | `runit_nfl` 1H | — |
| Team Total | 106 | SIM-RESEARCH | `nfl_dfs/markets.py` only (needs per-game DFS inputs) | — |
| 1H Team Total | 2 | NO_MODEL | — | — |
| Receptions | 611 | PROJ (N2) | P1R-B × N1 × m2, empirical-ratio pricer | N2 enrolled forward; receptions calibrated |
| Receiving Yards | 613 | PROJ (N2, N2-R challenger) | same, plus `n2r_recyds.py` | N2-R prereg, week-14 shadow windows scheduled |
| Rushing Yards / Passing Yards | 287 / 109 | PROJ (N2) | same | N2 forward |
| Passing TDs / Pass Attempts / Completions | 75 each | PROJ (P1R only) | `p1_reconstructed` | PropLine holdout only, not in N2 |
| Rush + Rec Yards | 113 | NO_MODEL (no joint distribution) | `showdown_mc` could supply one; not wired | — |
| Anytime TD | 1,128 | SIM-RESEARCH | `showdown_mc` anytime_td / td_2plus | not graded vs DK |
| 1H player yards | 71 | NO_MODEL | — | — |
| Alt Spread / Alt Total / Alt TT | 1,391 / 1,434 / 1,096 | NO_MODEL in the card path | `showdown_mc` could price; not wired | — |

## MLB (off-season: no current captures)

| Family | Status | Code path | Forward test |
|---|---|---|---|
| ML / RL / Total / Team Totals | PROJ + SIM-RESEARCH | `sportsedge_mlb_model` (frozen native) + `shared_inning_sim` (opt-in, uncalibrated advancement) | none while off-season |
| F5 ML / F5 RL / F5 Total / NRFI | PROJ + SIM-RESEARCH | same | — |
| Pitcher strikeouts (K1) / batter hits (H1) | PROJ | K1 and H1 preregs; Retrosheet challenger frozen | scored vs DK PropLine (tasks 17, 18, 23) |
| Batter HR / TB | SIM-RESEARCH | `shared_inning_sim` | — |

## PGA

| Family | Rows | Status | Code path | Note |
|---|---:|---|---|---|
| Outright / Top 5 / Top 10 / Top 20 (incl. ties variants) | 169 / 185 / 185 / 153 | SIM, but **NO_DATA** | `tournament_sim.simulate` (joint field; win_tie_fraction, top 5/10/20, make_cut) | Inputs must be `PREGAME_VERIFIED` strokes-gained values; the only wired source is DataGolf (paid, key-gated), so nothing runs under free-data rules |
| Make cut / matchups | 0 captured | NO_PRICE | sim emits make_cut | DK offered none in these captures |

## Gaps that need a decision (not actioned)

1. **CBB 1H spread, total and team total** are in the owner pricing scope but have no repo model. 1H is a held item, so building one needs Isaac's explicit go.
2. **PGA** has no free strokes-gained source, so the sim cannot run.
3. **NFL** has no relayed pricing scope. It is unclear whether the CBB/CFB rules (no alts, no props, ML band) apply to the NFL.
4. `models/cfb/test_cfb_run_it.py::test_prop_priced_from_usage_one_sided` was already **vacuous** on main: no prop row reaches the card, so `all()` passes on an empty list. It is flagged only, not repaired.
