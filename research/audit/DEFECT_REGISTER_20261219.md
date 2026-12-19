# SportsEdge hostile audit: defect register, Dec 19 2026 (PAPER / 0u)

**Scope:** this is the first pass of the Prompt 5 hostile audit, run against the Dec 19 frozen inputs for CBB, CFB and NFL. Every row below was reproduced on those exact inputs.
- Aggregates only. No prices, raw captures or private files appear here.
- No model logic was changed. Repairs that change model logic need the owner's per-item go, followed by preregistered out-of-sample validation.
- Where an open PR touches the same file (#617, #640 and #780 all touch `cbb_run_it.py`), the repair is proposed here rather than raced.

**Status legend:** NEEDS REPAIR · INSUFFICIENT EVIDENCE · BLOCKED · GOVERNANCE.

| ID | Sev | Sport / market | Code | Finding (reproduced) | Status |
|---|---|---|---|---|---|
| D1 | **P0** | CBB, all markets (inputs to HCA, SD, pace) | `models/cbb/cbb_run_it.py` (season `/games/teams` capture, one GET) | **Silent truncation at the provider's 3,000-row limit.** On Dec 19 the box capture returned exactly 3,000 rows covering only Nov 1 – Nov 28. All 978 finals after that have no possessions and are dropped (`no_possessions: 978`). HCA, SD, team pace and league pace are therefore fitted only on November games. The same code path already fails closed in `cbbd_prospective_capture.py` (`POSSIBLY_TRUNCATED_AT_PROVIDER_3000_GAME_LIMIT`), but this call does not. The season-games call (2,477 rows) will hit the same limit later in the season. | NEEDS REPAIR |
| D2 | **P0** | CBB spread / ML / TT (home sides) | `models/cbb/cbbd_native_score_model.py::fit_context` (HCA = mean residual) | **HCA is confounded with rating under-dispersion.** The fitted HCA is 5.24 (n 937). Regressing the residual on the rating-predicted margin gives slope **0.260 (SE 0.030)**, with intercept **3.20** at a predicted margin of 0. Mean residual by predicted-margin bin: −10: 1.50 · 0: 4.31 · 10: 7.45 · 20: 10.02 · 30: 10.37. The constant "HCA" is absorbing the fact that the ratings under-predict strong home favorites. Effect: about 2 extra points to the home side in evenly matched games, and too few points in blowouts. This may explain part of today's BIAS_SUSPECT tags (56 of 132 positive FG sides); not yet split by home/away. The fit is in-sample: the ratings snapshot is from Dec 19. A walk-forward test is blocked by D1, because the holdout has only 12 games with possessions. | NEEDS REPAIR (model; owner go) |
| D3 | P1 | CBB totals | CBB pricing (model total vs DK) | On today's slate the model's total minus DK's has a mean of **+3.53** and a median of +2.62 (SD 7.13); 59% of games lean Over. This is the same Over-bias pattern that CFB has (#431). It may be related to D1, since pace comes from November-only games. Needs graded evidence before any correction. | INSUFFICIENT EVIDENCE |
| D4 | P1 | CBB ML | card text in `cbb_run_it` | ML quotes refused by the owner's −179…+199 band are listed as "board row unmatched (OWNER_ML_BAND…)", which reads like a mapping failure (73 rows today). Cosmetic, but it caused a false "dropped moneylines" defect report. | NEEDS REPAIR (label only) |
| D5 | **P0** | NFL player props (all 6 supported files) | `models/nfl/runit_ledger.py::prop_row` | **Market anchoring presented as a model.** The prop "model mean" is the DK-implied mean multiplied by `1 + 0.6·(model total / DK total − 1)`. It carries no player information. On Dec 19 **39 of 39** props tilted the same way (model total / DK total = 1.054). Any prop "edge" is therefore one game-total bet repeated across correlated rows. | NEEDS REPAIR (model; owner go) |
| D6 | P2 | NFL player props | `runit_ledger.py` (`ONE_SIDED_VIG = 1.045`) | The vig is assumed even when DK posts both sides. Across the 39 two-sided props the actual hold averaged **5.8%**. The one-sided assumption overstates the Over no-vig probability by +0.46 to +0.87 pp (mean +0.62). | NEEDS REPAIR |
| D7 | P1 | NFL game lines | `runit_ledger.py::_bad_game` | **All-or-nothing input.** A game missing any 1H field is rejected outright, so its valid full-game spread, total and ML are not priced either. CHI@BUF was lost on Dec 19 this way. The fix is to price the families that are present and label the missing ones NO_PRICE. | NEEDS REPAIR |
| D8 | P1 | NFL PHI sides | R2 base projections (`runit_nfl.py::r2_base_projections`) | **Stale QB regime.** The PHI rating comes from the weeks-9–15 Milton stretch. The model has SEA by 7.6 against a market of −11.5, which produces the PHI ML (+77% raw EV) and 1H outlier holds. There is no QB-change or recency control. | NEEDS REPAIR (model; owner go) |
| D9 | P1 | CFB spread / ML | `sportsedge_cfb_model.py` (frozen, pinned) | **12.5-pt model–market gap** (Boise @ Texas): no opponent adjustment and no opt-out data. The bowl backtest had 0 of 10 cells survive. The owner declined a card-level gap rule on Dec 19, so the row remains on the card with a flag. | NEEDS REPAIR (model; owner go) |
| D10 | GOV | CFB owner scope | `models/cfb/cfb_run_it.py::apply_owner_price_scope` | main contains 3 commits authored `RECONSTRUCTED local` (`94183a91`, `7810054e`, `3e56998e`, merged via #777). `7810054e` ("Ruling B") removed the CFB ML band, so a +245 ML reached the Dec 19 card while the +200 card ML cap still stands in the owner scope note. On Dec 19 the owner declined to lower the runner cap to +200. Recorded here for provenance only; no change is requested. | GOVERNANCE |
| D11 | P2 | CBB SD | `cbbd_native_score_model._fit_sd` | The runner reports its own SD basis as `RETRO_PRIOR_FINALS_IN_SAMPLE_LIKELY_UNDERSTATED` (fitted 10.7 / 14.4) while pricing with the constants 12.5 / 17.0. The constants are not validated. This compounds D1. | INSUFFICIENT EVIDENCE |

## Proposed repairs and acceptance criteria

- **D1:** split the box capture into date windows of 1,400 or fewer scheduled games (sized from `season_rows`, the same pattern as `plan_player_windows`), each with its own receipt.
  - Fail closed (Hold) on any window that returns 3,000 or more rows, and apply the same check to the season-games call.
  - **Acceptance:** `no_possessions` falls to (finals without a box score), with no row-limit hit.
  - **Regression test:** a fake provider that returns 3,000 rows must Hold.
  - **Coordination:** `cbb_run_it.py` overlaps PRs #617, #640 and #780, so this goes to whichever of those lands first.
- **D2:** challenger HCA-J. Fit HCA and a rating-slope b jointly on prior non-neutral finals (point in time), then price the margin as `b·x + HCA`.
  - **Preregistration:** walk forward on finals after D1 is fixed; the paired margin MAE improvement must have a 95% CI above 0.
  - It must beat both the current model and the DK no-vig spread on the same games.
  - Only after the owner gives a go.
- **D5 / D6:** an independent player-level prop model already exists in research (N3 / PropLine). Card prop rows should be labelled MARKET_SCALED rather than independent until a challenger passes. For D6, use DK's two-sided price when both sides are posted.
- **D7:** price each family independently.
- **D8:** a QB-change indicator challenger, preregistered.
- **D9:** CFB opponent adjustment and opt-out intake, both already listed in the remaining work.

Everything above was run at $0, locally, on frozen inputs.
