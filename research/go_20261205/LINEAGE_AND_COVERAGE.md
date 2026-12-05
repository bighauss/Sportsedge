# SportsEdge data lineage, coverage matrices and missing paths — Dec 5 2026

PAPER / 0u / NON_COUNTED. Read from `main` at `ccb3c4d` plus Rocky's captures. Status words:
PRICED (repo model gives an independent probability), ANCHOR_ONLY (probability built from the market
line itself), NO_MODEL, NO_POSTED_LINE, REJECTED, BLOCKED. Nothing here is a validated play.

## 1. Line location (which captures were used)

All DK captures are Rocky/Muse files in Drive folder `12uMlp8ALLRk_pC2YalTuVJHTidSQULHn`, read through the
Drive connector this session has. Only the Dec 2 CBB close was also posted in full on #57; the Drive copy is
byte-identical to it. Drive-only files are NOT committed (public repo); identity is by Drive ID + SHA-256.

| File | Drive ID | Rows | SHA-256 (first 16) |
|---|---|---|---|
| cbb_lines_20261130_morning.csv | 1bKodR9ap_-Z1WBDks19kfyqhpl_uea8Q | 62 | 9434f5c22efc8689 |
| cbb_lines_20261201_morning.csv | 1PPdSU9f5oRcDr3Lpduj8zaPHJYyKMmye | 387 | 4498823a358e974c |
| cbb_lines_20261202_morning.csv | 1hToFZihyGZSdk_PaV7ri_7essr_cLnWb | 587 | 851c9a205dd817c2 |
| cbb_lines_20261202_close.csv (also #57 c7362503330) | 1iXJM7BxOikFhABtTZZliKiJKtBH82UJi | 408 | 032268feb28d4cde |
| cbb_lines_20261203_morning.csv | 1m9fjf1332BvUCrTcjnjtjnZtjC4wk7og | 164 | 16998f33386386b6 |
| cbb_lines_20261203_close.csv | 14_QZJOSreaCF9VAVx5VsFPUl4yCKjSG5 | 156 | 1eaa5ebe438383b1 |
| cbb_lines_20261204_morning.csv | 1uMx72zL2uLt0h9fxW_h3mq5TwHSMWwZp | 186 | c5ca705ae322d256 |
| cbb_lines_20261204_close.csv | 1v-nafgMIzuaty5l9Jc7iT1Q-rVzBbmOh | 1435 | e392c302969039a1 |
| cfb_lines_20261201_tuesday_open.csv | 1q74wOVXYaLsv8spO05XDEoVACv_uyOQl | 53 | 6ea9c1fe3a0b08b1 |
| nfl_lines_20261201_tuesday_early.csv | 1PuiP3yeCJ2przSCEb5DYUcd5K8blpaeY | 424 | 8e0fb014c5dc045e |
| nfl_props_20261129_morning.csv | 1OcIBSfi1-XAoYvjwF8k8pJCb77XWQaRC | 690 | 054b97f8b17fd4bb |
| nfl_props_20261203_primetime_close.csv | 1S7fq-VRREutFlISzjOWFSvcBOHSlm9lr | 85 | e71a0f54e61faf90 |
| pga_lines_20261130_monday_open.csv (branch of #646) | 1Z36Gucofr6Gw5h6cqcjlIztz9K7Fj0Lh | 40 | — |
| pga_lines_20261202_wednesday_close.csv (branch of #646) | 1mToRZFwpIXc4xpAgEWrrln5Gsb7Iyofy | 90 | — |

Also used (already in repo): `models/cbb/lines/board_2026-11-21_0914CT_CBB.csv`,
`board_2026-11-24_operator_transcript.csv`, `board_2026-11-25_0900CT_operator_transcript.csv`.
Not found in Drive or #57: any Dec 5 file, including `cfb_lines_20261205_evening.csv` used for the Dec 5 CFB card.

### DATA DEFECT: Dec 2 CBB close capture is AWAY perspective for 40 of 49 checkable games
The team-total ladder arbiter (`sportsedge/odds/dk_capture.py::arbiter`) passes every other file (195 CBB games
OK) but flags 40 games in `cbb_lines_20261202_close.csv`. Example, same game, same day:
morning `Ball State @ Akron, Spread -12.5 (-118/-103), Moneyline -900/+600` vs close
`Spread +12.5 (-112/-108), Moneyline +575/-850`, while the close's own team totals are Akron 75.5 / Ball State 62.5.
Spread and Moneyline rows are both recorded from the away side; totals and team totals are unaffected.
Any morning→close CLV pair on these 40 games shows a phantom ~25-point move. The original file is not edited.

## 2. Data lineage per sport
`input → vintage → transformation → model output → DK comparison → EV`

**CBB (operative = Rocky's workspace; repo = `models/cbb`)**
| Input | Vintage | Transform | Output | DK compare | EV |
|---|---|---|---|---|---|
| Torvik ratings/tempo (operative) | daily pull, Rocky workspace | frozen v5 engine | margin, total, TT | DK main + alt ladders | v5 EV at DK price; Platt a=−0.0066 b=0.4914 reported, not applied |
| CBBD ratings/games (repo) | `cbbd_prospective_capture` receipts | `cbbd_native_score_model` | margin/total | DK via `cbb_pricing` (needs event id + tip) | `cbb_pricing` EV, blend_weight_model 0.25 EXPERIMENTAL |
| ESPN box scores (research, this pass) | sportsdataverse 2024–2027 | pace×efficiency, pace shrinkage k=3 | total | DK totals 253 games | research only (§4) |
| Player minutes/usage | **none in repo** | — | — | props posted Dec 4 | NO_MODEL |

**CFB (`models/cfb/sportsedge_cfb_model.py` via `cfb_run_it.py`)**
| Input | Vintage | Transform | Output | DK compare | EV |
|---|---|---|---|---|---|
| CFBD advanced stats, PPA, havoc | Vintage 5, 891 rows (Rocky) | regress + league means | team ratings | — | — |
| SP+ (CFBD) | weekly | blend 0.30 fit / 0.20 SP+ / 0.50 market | margin, total, TT, 1H | DK Spread/ML/Total/TT | blend EV at DK price |
| CFBD player usage | weekly | prop means | rush/pass/rec yds, receptions | DK props (none captured yet) | — |
| Weather (open-meteo), injuries | game day | adjustments; runner exits unless `--allow-no-injury-feed` | — | — | — |

**NFL (`models/nfl/runit_nfl.py` + `runit_ledger.py`)**
| Input | Vintage | Transform | Output | DK compare | EV |
|---|---|---|---|---|---|
| nflverse ratings / EPA (PIT) | weekly | R2 key-weighted (spread/total), V3 (ML/1H) | margin, total, 1H | DK Spread/Total/ML | at validated card weight 0.0 → market-first |
| DK prop line | capture | cv/elasticity around the line | prop prob | same line | ANCHOR_ONLY (no independent mean) |
| TD-share model | `nfl/research/data/td_compact.csv` | research only | ATD prob | not wired | NO_MODEL in runner |

**PGA (`models/pga/tournament_sim.py`)**: measured SG (ott/app/arg/putt) + round SD → joint field sim → win
(tie fraction), top 5/10/20, make cut → DK Outright/Top-N. Players without measured SG are UNPRICEABLE.
Live free SG source not wired (DataGolf account unauthorized; #646 research snapshot only).

**MLB (`models/mlb/sportsedge_mlb_model.py`)**: probable pitchers, Statcast arsenal, park, weather, umpire →
ML/RL/Total/F5/NRFI/K/HR/hits/TB. No captures until late March 2027; no capture-format adapter tested on MLB.

## 3. Coverage matrices (posted rows in the captures above → repo runner status)
Produced by `python -m sportsedge.odds.dk_capture --sport <S> <files>`.

**CBB (8 files, 3,385 rows)**: SPREAD 241, TOTAL 241, ML 223, TEAM_TOTAL 470, ALT_SPREAD 296, ALT_TOTAL 296,
ALT_TEAM_TOTAL 482 → PRICED (`cbb_pricing`). 1H_SPREAD 233, 1H_TOTAL 233, 1H_ML 229, 1H_TEAM_TOTAL 122 →
NO_MODEL (1H held). PLAYER_POINTS 52, REBOUNDS 50, ASSISTS 39, THREES 25, PR 55, PA 49, PRA 49 → NO_MODEL
(props held; no minutes/participation source). Label drift seen and unified: "Alt Spread"/"Alternate Spread",
"Pts+Reb"/"Pts + Reb", "3-Pointers Made"/"Threes".

**CFB (1 file, 53 rows)**: SPREAD 11, ML 11, TOTAL 11, TEAM_TOTAL 20 → PRICED. 1H spread/total → NO_POSTED_LINE
(model can price). Alt lines, 1H ML → NO_POSTED_LINE and NO_MODEL if posted. Props → NO_POSTED_LINE
(model can price rush/pass/rec yds, receptions); Anytime TD → NO_MODEL.

**NFL (3 files, 1,199 rows)**: SPREAD 15, TOTAL 15, ML 15 → PRICED. TEAM_TOTAL 30 → NO_MODEL.
Pass/Rec/Rush yds, receptions, pass TDs, rush+rec yds (554 rows) → ANCHOR_ONLY. Anytime TD 502,
Pass attempts 34, Completions 34 → NO_MODEL. 1H families → NO_POSTED_LINE in these files.

**PGA (2 files, 130 rows)**: Outright 40, Top 10 40, Top 5 20 → PRICED (uncalibrated sim). Matchup 30 → REJECTED.
Top 20 / make cut / FRL → NO_POSTED_LINE (FRL NO_MODEL).

**MLB**: NO_POSTED_LINE for every family until captures start (late March 2027).

## 4. Missing projection paths (missing input → responsible lane)
1. Repo runners cannot read Rocky's capture CSV: no reader for this format; CBB/NFL runners require DK event id +
   tip time the CSV lacks. Earliest broken link = parser/identity. Adapter + census built this pass
   (`sportsedge/odds/dk_capture.py`); wiring it into the runners still needs an ESPN-schedule tip/ID join → Claude.
2. Dec 2 CBB close spread/ML in away perspective (40 games) → Rocky (capture) to confirm and re-issue or annotate;
   CLV ledger pairs on those games need re-check → Rocky.
3. Dec 5 captures (CBB morning, CFB `cfb_lines_20261205_evening.csv`) not in Drive or #57 → Rocky.
4. CBB props: player minutes/participation source → data lane; model held pending owner go.
5. CBB 1H: held pending owner go.
6. NFL team totals: no family in `runit_nfl` → Claude (needs owner go: model-logic).
7. NFL Anytime TD: independent TD-share model research only, not wired → needs owner go + validation.
8. NFL props are ANCHOR_ONLY: no independent player mean in the runner → model lane, owner go.
9. NFL pass attempts / completions: no family → owner go.
10. CFB alt lines and 1H ML: no path → owner go.
11. PGA: live free SG input not wired; FRL not modelled; dead heat not settled; `make_cut` = 0 with no cut
    (bug; fix sits on `claude/pga-sim-no-cut-make-cut` but `tournament_sim.py` is under the Nov 15 code freeze pin,
    so it needs a versioned freeze transition) → Claude + owner.
12. MLB: pipeline built but untested on captures; no live data until March → Claude (build/backtest only).

## 5. GO backtests (details in `results/`)
See `PREREGISTRATION.md` (committed before results) and the two result JSONs.
