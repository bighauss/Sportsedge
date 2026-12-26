# Preregistration: line replay and recalibration challengers (NFL props, NFL game lines, CBB, CFB). PAPER / 0u

**Status:** written and committed **before** any later-half (hold-out) row is scored. The registration
time is the commit time of this file. `run.py score` refuses to run unless the params file's sha256
appears below. Each sport's hold-out is scored **once**. No outcome of this test is an edge claim, no
challenger touches a card, a ledger, a frozen model or an official weight (NFL weights frozen through
Week 18; CBB and CFB card model weight stay 0). WL2/WL3 code and params are imported read-only and are
not modified; their forward tests are unaffected.

Owner ask (2026-12-26): "take lines run our model see where we were right and wrong and repair adjust
recalibrate be more accurate".

## Data (private rows, never committed; hashes only)
- Capture harvest `harvest/rows_LOCAL.jsonl` (83,658 rows; frozen copy sha256
  `23e1a594eef5a5b23e61d0267feb66f19cd09c68ccedda806c65ce6497ff5abc`). Used: DK only, two-sided,
  `pair_check == OK`, full game, capture time **not** from zip file mtime (`capture_utc_basis != file_mtime`).
  Only snapshots with capture time strictly before kickoff count; per line the **last** pregame snapshot is
  graded and the first is kept for movement (descriptive only).
- nflverse release assets (free): `games.csv` sha256 `9e62b37c…71e262`, `stats_player_week_2026.csv`
  `179fb332…edafe` (captured 2026-12-26T00:49Z).
- CBB: college_recal replica rows `cbb_rows_LOCAL.json` sha256 `96c3a250…a57cc` (CBBD box scores and lines
  already on disk; **no CBBD/CFBD call made**). CFB: CFBD games/lines 2023–2026 already on disk.
- Row files (`replay/*_LOCAL.json`): NFL props `2526e6a8…0c3a03`, NFL games `a9433fca…cd3f10`,
  college `5a0751a6…62e9e8`.

## Point-in-time models replayed
| Sport | Model | As of |
|---|---|---|
| NFL props | frozen WL3 (`research/nfl_props_wl3`, params sha `bda42723…1630`), outs mode **none** (no hindsight inactives) | WL3's own rule: weeks before the game week |
| NFL game | official R2 via `models/nfl/runit_nfl.r2_base_projections`, priced as runit prices it (key-number margin PMF; total normal SD) | finals strictly before min(ET game day, ET capture day) |
| CBB | college_recal frozen-method replica (venue-blind ridge, 4-day refits), SD 12.5 margin / 17 total (card constants) | replica rows trained only on days before the capture day (272 rows dropped) |
| CFB | **CFB-R, a disclosed replica, not the frozen CFB model** (weighted ridge margin ratings; see `build_college.py`), ML only; totals are governed by C431-A and not touched | finals strictly before the week's first kickoff |

CFB and the CBB untimed archive have **no capture times** (provider archive lines, `UNTIMED_ARCHIVE`).
CBB_ARCHIVE_ML is diagnosis only. CFB is the only sport scored on untimed lines; its verdict is labelled so.

## Split (fixed by date, not by result): earlier half of unique dates = fit, later half = hold-out
| Sport | Rows | Cut (hold-out starts) | Fit rows | Hold-out rows / games |
|---|---|---|---|---|
| NFL_PROPS | 1,690 (W12–15) | 2026-12-08 | 941 | 749 / 18 |
| NFL_GAME | 167 (W12–15) | 2026-12-13 | 78 | 89 / 30 |
| CBB (timed: ML, spread, total) | 1,246 | 2026-12-07 | 619 | 627 / 220 |
| CFB (ML, untimed) | 3,600 (2023–2026) | 2025-09-02 | 1,427 | 2,173 / 2,173 |

Only fit-half rows were read for the diagnosis (`diagnosis/diag_early_*.json`) and for fitting.

**Prior exposure (disclosed; the hold-outs are not virgin data):**
- NFL props Weeks 12–15 were read as DIAGNOSTIC rows by WL1, WL2 and WL3. These challengers were not fit
  on them, but WL3 itself was designed after WL2's diagnostic of Weeks 12–13 (fit half here).
- CBB Dec 6–19 was scored on 2026-12-26 by college_recal (score-level MAE of LIN/MKT vs the CBBD archive
  line). The CBB hold-out here (Dec 7–17) overlaps it. Different metric and candidates, same games.
- NFL Weeks 14–15 R2 card rows were graded by other lanes. CFB 2025–26 lines were used by CFB totals work
  (C431-A); the CFB-R replica's moneyline has never been scored.

## Challengers (at most 3 per sport; fitted on the fit half only; frozen in params files)
- **BLEND**: per market, `P = sigm(w·logit(p_model) + (1−w)·logit(p_dk))`, w on a 0.01 grid in [0,1].
- **MISS** (DK-miss correction): `logit P = logit(p_dk) + b0 + b·z(features)`, ridge logistic, λ by
  date-blocked CV inside the fit half from {1, 10, 100, 1000}. Features: model−DK logit gap plus point-in-time
  sport features (`run.py SPORTS[...]["miss"]`).
- **PLATT**: per market, `P = sigm(a + b·logit(p_model))` (model alone, recalibrated).

| Params file | sha256 |
|---|---|
| `params_NFL_PROPS.json` | `fcc54ed7d1a4d1e19ae9c1affe84647e6387ba2d8da23a0a8fd65adbc5b51f1d` |
| `params_NFL_GAME.json` | `f61d67a6711cc3f763ee7433ca48ed215f4efea7257ccf724a0057f04a349f0f` |
| `params_CBB.json` | `e346abc03185885bc5011d764726681011cb5923f956e3b8a8b0dcf3b733c44a` |
| `params_CFB.json` | `ef6fc29a22decf49adadaa9e6195d18d40c88915bb43584f39298c0ffa75f395` |

Fitted values already visible: BLEND weights are 0 for every NFL game, CBB ML/spread and CFB market (CBB total
0.16; props 0–0.91 by market); MISS chose λ = 1000 (essentially intercept only) for NFL game, CBB and CFB.

Code at registration: `core.py` `030359d9…32d9c9`, `run.py` `84753b0b…e9c2b4`, `build_nfl_props.py`
`b1a1e75e…76c2d`, `build_nfl_games.py` `ea4f8fe0…623fa5`, `build_college.py` `64f2ea52…33d7e6`.

## Metric and rule (per sport; scored once)
- Per row Δ = log loss(challenger) − log loss(DK multiplicative no-vig), same rows for all three.
- Game-clustered percentile bootstrap, 10,000 resamples, seed 20261226; one-sided p = share of resamples with
  mean Δ ≥ 0. **Holm** across the sport's 3 challengers at α = 0.05.
- **PASS** iff Holm rejects, the game-clustered 95% upper bound of Δ is < 0, **and** n ≥ 300 rows.
  n < 300 → **INSUFFICIENT_N** (expected for NFL_GAME, n = 89). Otherwise **FAIL**.
- Reported, not part of the rule: date-clustered CI, Δ vs the uncorrected model, per-market Δ, later-half and
  full-period segment diagnosis (computed only after scoring), DK calibration, open→last movement vs model
  (descriptive; closing-line value is **not** a criterion).

## After scoring
All challengers (passing or not) are frozen as scored and re-run on future captures whose kickoff is after a
FORWARD freeze commit, under a separate `FORWARD_PREREG.md`. A PASS here earns forward testing only; nothing
ships. PAPER / 0u.
