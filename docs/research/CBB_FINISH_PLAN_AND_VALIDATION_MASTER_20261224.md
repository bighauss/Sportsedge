# CBB Finish Plan & Master Statistical Validation Protocol (PAPER / 0u)

- **Date**: 2026-12-24 (CT)
- **HQ Issue**: https://github.com/bighauss/Sportsedge/issues/687
- **Status**: **PAPER / 0u — research only. Zero families validated.** Merge pause remains active; no workflow activation; $0 spend; free public sources + private DraftKings rendered-page captures only.
- **Frozen Model Protection**: `models/cbb/sportsedge_cbb_model.py` (git blob `8bbe83b7a17d184b3521094b40e00be66ba0f852`), `models/cbb/cbbd_native_score_model.py`, and `engine/sportsedge_v5.py` are untouched.

---

## 1. Live CBB PR & Codebase Inventory (verified on `main` `4145643c`)

Baseline full CBB test suite on `main`: **748 passed, 7 skipped, 240 subtests passed, 0 failed**.
Code-freeze transition check (`research/freezes/verify_versioned_transition.py`): **PASS** (`VERSIONED_CODE_IDENTITY_ONLY_PAPER_0U`, 13 files).

| Item / PR | Scope | State (2026-12-24) | Local Tests | Notes / Overlaps |
|---|---|---|---|---|
| **#831** (consolidates **#819, #823, #828, #829**) | Replay exit-code guard (#425), `cbbd_paper_card` slate determinism, #333 reciprocal quote guard wrapper, offline capture CSV → RUN IT bridge converter | Open Draft (`477e7c55`, `MERGEABLE`) | 499 passed, 208 subtests | Supersedes #819/#823/#828/#829; zero frozen edits |
| **#830** | Slow-track preregistered design for CBB G2 monotone disagreement shrinkage (#329) (+ NFL/CFB designs) | Open Draft (`8e9327ac`, `MERGEABLE`) | Docs only | Shadow design only; no live blend |
| **#768** | CP1 player-prop exact-fixture shadow sidecar (`research/cbb_player_props/cp1_card_sidecar.py`) | Open Draft (`54f53277`, `MERGEABLE`) | 1 passed (`PYTHONPATH=.`) | Disjoint from `cp1_cli.py`; `NO_GRADER` / `NO_DATA` vs DK |
| **#765** | Pregame Torvik & Haslametrics peer card sidecar (`research/crosscheck/cbb_peer_card.py`) | Open Draft (`6cf8fc65`, `MERGEABLE`) | 6 passed, 3 subtests (`PYTHONPATH=.`) | Diagnostic cross-check only; not a card blend |
| **#669** | Team-Total Over forward preregistration (away-underdog segmentation) | Open Draft (`df99c20d`, `MERGEABLE`) | Docs only | Covers TT Over subset only; extended by TT-2 |
| **#663** | SE-D020 CBB PIT backtest function/dependency pin | **CLOSED** (orphaned: base #581 closed unmerged) | Rescued on `main` | Standalone Python-version-independent AST closure + blob pin added in `research/cbb_calibration/test_cbb_projection_pin.py` |
| **#617** | Preserve independent forecast & tag market-conditioned ML pricing (`cbb_pricing.py`, `cbb_run_it.py`) | Open Draft (`9ab64cae`, `MERGEABLE`) | 47 passed, 56 subtests | Overlaps `cbb_run_it.py` with #831 and #780; needs exact-head review |
| **#792 / #787 / #779** | Public metadata-only receipt, GH Actions season input, pinned Run It receipt hash | Open (Dot / Build) | Existing | Active teammate PRs; branches untouched |
| **Audit C1 / C2** (`AUDIT_2H_PROPS_SGP.md`) | Out-of-scope market coverage inventory & 1H label | **Already fixed on `main`** | Verified in `test_cbb_coverage_inventory.py` | Confirmed `coverage_inventory()` lists 2H, COMBO, PLAYER/PROPS, SGP |
| **Audit P2 / P3** (`AUDIT_2H_PROPS_SGP.md`) | CP1 silent league-pace fallback on unmatched opponent; missing 14-day recency gate | **Fixed in this PR** | Red → Green in `test_cbb_props.py` | Fail-closed `NO_DATA: UNMATCHED_OPPONENT` & `NO_MODEL_STALE_PLAYER_LAST_PLAYED_OVER_14D` |

---

## 2. Ordered CBB Finish Plan (Step 3 of 9-Step Audit Plan)

1. **Stage 1 — Non-Model Plumbing & Integrity (Ready for Independent Review)**
   - Merge order after independent exact-head review: `#831` (consolidated capture converter, reciprocal quote guard, slate determinism, replay exit code) → this PR (CP1 P2/P3 fail-closed guards, SE-D020 AST pin, slow-track preregistrations) → `#617` (rebased cleanly onto `#831` for probability lineage) → `#765` & `#768` (sidecars) → `#792` / `#787` / `#779`.
2. **Stage 2 — Daily Point-in-Time Data Archival (Eliminating Defect D6)**
   - Archive daily pre-tip CBBD adjusted ratings (SHA-256 receipt + UTC observation timestamp) so the native model can be backtested without relying solely on ridge replicas.
   - Maintain private DraftKings rendered-page pre-tip captures (FG, 1H, and once available: 2H, alternate ladders, player props) under `0600` local permissions.
3. **Stage 3 — Grading & Settlement Verification**
   - Two genuinely independent result sources for Grade It CBB, canonical event IDs, status-aware settlement (push/void/postponed), and explicit verification of DraftKings house rules for 2H OT inclusion and HT/FT regulation vs OT before enabling C2H pricing.
   - Build a box-score prop grader for CP1 (currently `NO_GRADER`).
4. **Stage 4 — Slow-Track Statistical Validation & Chronological Holdout Backtesting**
   - Execute each preregistered challenger strictly out-of-sample against DraftKings closing no-vig benchmarks (see Section 3 and `docs/research/CBB_STATISTICAL_CHALLENGERS_PREREG_20261224.md`).
   - Current empirical baseline (`research/cbb_audit_20261221/AUDIT.md`, season 2026 PIT): Total MAE 14.1 vs DK 13.4; Margin MAE 9.9 vs DK 8.8; disagreement slope vs DK ≈ 0 (95% CI upper ≤ 0.17). **No edge over DraftKings is demonstrated.**
5. **Stage 5 — Certification Gate (Owner + Independent Review Only)**
   - Individual market families may leave `PAPER / 0u` only after clearing the chronological holdout, calibration, multiple-testing, and prospective forward-window gates below.

---

## 3. Master Statistical Validation & Multiple-Testing Protocol (Edge vs DraftKings)

### 3.1 Non-Negotiable Leakage & Data Rules
- **Chronological holdout**: Every parameter fit uses strictly games with `tip_utc < eval_freeze_utc` and capture files with `observed_utc < eval_freeze_utc`. No random k-fold splits across dates; no future-to-past normalization.
- **DraftKings benchmark**: Same-book, same-period, same-identity, same-capture-epoch two-sided DraftKings quotes only (enforced by `models/cbb/cbb_reciprocal_quote_guard.py`). Never fabricate quotes, timestamps, or probabilities.
- **Full attempted denominator**: Never drop losing buckets, wide-disagreement games, or non-convergent rows post hoc; every attempted game appears in the denominator with an explicit status code.

### 3.2 Primary Evaluation Metrics (Every Market Family)
For each market family $m \in \{1, \dots, M\}$ ($M = 8$: FG Spread, FG Total, FG Moneyline, FG Team Totals, 1H, 2H, Alternate Lines, Player Props):
1. **Proper Scoring Rules**: Out-of-sample **log-loss** and **Brier score** vs DraftKings closing no-vig probability ($\Delta \text{LogLoss} = \text{LL}_{\text{model}} - \text{LL}_{\text{DK}} < 0$ required).
2. **Calibration**: 10-bin Expected Calibration Error (**ECE**), Platt calibration slope (target $[0.85, 1.15]$) & intercept (target $[-0.10, +0.10]$), and push-adjusted whole-line accuracy.
3. **Disagreement Signal**: Regression slope of realized outcome residual on $(p_{\text{model}} - p_{\text{DK}})$ with game-date cluster-bootstrap 95% CI strictly $> 0$.
4. **Economic Benchmark**: Push-adjusted flat-1u paper ROI at posted DraftKings prices with game-date cluster-bootstrap 95% CI (accounting for same-slate correlation across games and same-game correlation across markets).

### 3.3 Multiple-Testing Correction & Harm-Stop Rules
Because $M = 8$ CBB market families (and multiple challengers within families) are tested on overlapping slates:
- **Primary FWER control**: **Holm-Bonferroni** step-down procedure at $\alpha_{\text{FWER}} = 0.05$ across all $M = 8$ market-family primary hypotheses ($H_{0,m}: \mathbb{E}[\Delta \text{LogLoss}_m] \ge 0$ AND $\mathbb{E}[\text{ROI}_m] \le 0$). Ordered $p$-values $p_{(1)} \le \dots \le p_{(M)}$ must satisfy $p_{(k)} \le 0.05 / (M - k + 1)$ using block-bootstrap $p$-values clustered by slate date.
- **Secondary FDR diagnostic**: **Benjamini-Hochberg** at $q = 0.10$ reported for research triage only — never sufficient by itself for certification.
- **Minimum sample size**: $\ge 300$ distinct out-of-sample graded games per full-game/1H family ($\ge 150$ prospective forward-window games after preregistration freeze).
- **Harm stop**: Any forward-window challenger whose cumulative log-loss exceeds DK no-vig by $> +0.015$ or flat-1u paper ROI drops below $-8.0\%$ after $n \ge 75$ graded games is automatically halted (`KILLED`).

---

## 4. Explicit Blockers Requiring Owner (Isaac) Input
1. **#456 (Nov 22 CBB PDFs)**: Private historical CBB PDFs are not on the box; historical reconciliation stays **BLOCKED** (never fabricated).
2. **Defect D6 (Daily PIT CBBD Rating Archive)**: CBBD adjusted ratings are snapshot-only; honest native-model historical backtesting requires daily archived snapshots going forward.
3. **#323 (Player Availability)**: Official conference availability census data captured at game time is required before `research/audit/cbb_availability_shadow_fit.py` can run out-of-sample.
4. **DraftKings 2H / Alt-Line / Player-Prop Captures & House Rules**: No DK 2H, alt-ladder, or prop quotes exist on disk yet, and DK's 2H OT & HT/FT settlement rules must be confirmed before C2H/CP1 validation.
5. **Independent Review & Governance**: Merge pause remains active; exact-head independent review is required before any PR merges.
