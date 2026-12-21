# CBB audit, Dec 21 2026: verified on main `ed61f5e` (PAPER / 0u)

Scope: the official CBB RUN IT path (`models/cbb/cbb_run_it.py` → frozen `cbbd_native_score_model.py`
→ `cbb_pricing.py` → C1H first-half adapter). Each item was checked on the current head or on this
season's live capture. Old reports were not reused unless re-run. No DK prices are published here;
the board figures are counts and means.

## Bottom line
- The pricing arithmetic is sound. The data pipeline is now complete.
- **The model has no demonstrated edge over DK.** On season 2026, point in time:
  - Total MAE: model 14.1, DK 13.4.
  - Margin MAE: model 9.9, DK 8.8.
  - The slope of results on model-vs-DK disagreement is about 0 (95% CI upper ≤ 0.17).
- So the card weights the model at 0.10 (#805). Any "edge" it shows is a small lean against DK, not a validated +EV.
- **Overall rating: 38 / 100.** Not production-ready. Stays PAPER / 0u.

## Defect inventory

| # | Defect | Severity | Evidence | Status |
|---|---|---|---|---|
| D1 | Season finals and box-score captures truncated at the provider's 3,000-row page (box scores ended Nov 28; 1,103 of 2,596 finals had no possessions) | Critical | Live capture, Dec 21 | **Fixed** #802 (7-day chunks; a full page fails closed) |
| D2 | Card selected and ranked plays by raw model EV (+30–52%) although the model shows no signal against DK | Critical | Season-2026 slope ≈ 0 | **Fixed** #805 (card EV at model weight 0.10; raw EV kept as diagnostic) |
| D3 | Blowout-excluded spreads (\|spread\| > 15) could reach the ranked list | High | Dec 21 board: 2 rows | **Fixed** #805 |
| D4 | Over bias from league-pace drift: the season-mean pace runs above current pace (72.4 → 69.2 in 2026) | High | Hold-out possession bias −1.38 | **Challenger** P1 in forward window (150 games, harm stop at 75); not promoted |
| D5 | HCA estimated in-sample from the same games that set the ratings. Buy games (stronger team at home) inflate it. | High (method) | `hca_pit.py`, below; `research/cbb_hca_h1/RESULTS_2026.md` | **Closed: rejected.** The preregistered challenger H1 (out-of-sample shrunk HCA, PR #808) was KILLED on the 2026 screen. Home bias moved −3.301 → −1.483, outside the ±0.5 limit, and margin MAE on DK games moved 9.512 → 9.195 vs DK 8.846. H1 disagreement slope vs DK −0.186 [−0.373, −0.009] (baseline −0.192 [−0.386, −0.009]). The frozen HCA stays unchanged; PR #813 sets the CBB card to model weight 0. A new HCA idea needs a new preregistration. |
| D6 | CBBD adjusted ratings are a current snapshot, not point in time. The frozen model cannot be backtested honestly; every historical read uses a ridge replica. | High (validation) | Provider limit | **Open**: needs ratings archived daily from now on |
| D7 | Fixed SDs 12.5 / 17.0 (CONFIG_CONSTANT_NOT_FITTED) | Low | Replica out-of-sample error ≈ 12.4 / 17.7 (MAE × 1.2533) | Accept; within about 0.7 pt |
| D8 | P1 fixes pace only; late-season total bias flips to +2.6 (efficiency rises as pace falls) | Medium | RESULTS_2026.md | **Open**: an efficiency-drift challenger needs its own plan |

Checked and found working (no defect):
- American odds validation (rejects \|odds\| < 100 and non-int).
- Multiplicative no-vig.
- Push mass on whole lines.
- EV refunds pushes.
- The blend keeps the push mass fixed.
- C1H uses a hash-pinned fit with fitted TRAIN SDs.
- Owner price-band refusals are listed with a reason, never dropped.
- Pass reasons on Dec 21:
  - 5 `UNMAPPED_CBBD_TEAM_ID`, all non-D1 opponents.
  - 5 `NEUTRAL_SITE_UNVERIFIED`, venue registry gaps. The engine fails closed rather than guessing.

## D5 evidence: point-in-time HCA, season 2026

Setup: `python research/cbb_audit_20261221/hca_pit.py BOXES LINES OUT`. Weekly freezes from Dec 1 to Mar 9. Fit on prior finals only, then project the next 7 days' non-neutral games (n = 3,464, of which 3,187 have a DK line).

| | in-sample HCA (Dec 1 → Mar 9) | home-margin bias (actual − pred) | margin MAE |
|---|---|---:|---:|
| venue-blind ratings + mean residual (frozen method) | 10.0 → 5.3 | −3.67 | 9.90 |
| ridge ratings with HCA column | 15.2 → 6.0 | −5.87 | 11.00 |
| DK line | | −0.15 | 8.87 |

Out of sample, the home edge implied by results is **3.72**, and by DK lines **3.75**. Both in-sample estimates run high all season and shrink toward the truth as the ratings mature. The cause is rating shrinkage plus buy-game scheduling.

Caveat: this is a replica, not CBBD ratings. The frozen model's live HCA was 4.80 (n = 1,749) on Dec 21, between the replica's in-sample values and the out-of-sample truth.

## Market coverage on the Dec 21 board (46 games)

| Market | Status |
|---|---|
| FG spread / total | 38 priced; 8 pass (5 neutral-site unverified, 5 unmapped team, counted per game) |
| FG moneyline | 10 priced; the rest refused by the owner band −179..+199, or no quote |
| FG team totals | Priced through ladders (frozen model's team points, fitted SD factor) |
| 1H spread / total / team totals / ML | C1H (DK-FG-line-anchored, unvalidated); ML tie assumed push (DK rule not verified) |
| Alt spreads / totals | Refused by code unless `PRICE_CBB_ALTS` |
| 2H, player props, SGP | Not audited today; not on this board |

## Component ratings (out of 100, evidence-weighted)

| Component | Rating | Why |
|---|---:|---|
| Data capture & integrity | 78 | D1 fixed, fail-closed, hashed receipts; ratings not point in time (D6) |
| Pricing math (odds, no-vig, push, EV) | 85 | Checked; no defect found |
| Card selection | 70 | Market-anchored after #805; still unvalidated forward |
| Pace / possessions | 50 | D4; challenger pending |
| Efficiency ratings | 40 | Snapshot only, so it cannot be validated (D6) |
| Home-court | 40 | D5 |
| Score distribution / SDs | 60 | Normal, fixed SDs consistent with error size; no OT or foul-out modeling |
| First half (C1H) | 50 | Anchored on DK FG lines; forward results pending |
| Predictive edge vs DK | 10 | MAE worse than DK; signal slope ≈ 0 |
| **Overall** | **38** | |

## Prioritized remaining work
1. Archive CBBD adjusted ratings daily (fixes D6), so a true point-in-time backtest becomes possible. $0 (same API).
2. Pre-register an HCA challenger (D5): an out-of-sample-fitted or shrunk HCA, screened on 2026 with the same rules as P1. Done: H1 (#808), KILLED.
3. Let P1's forward window run (D4). Promote or reject by its preset rule only.
4. Efficiency-drift challenger (D8), with its own test plan.
5. Audit 2H, player props and SGP correlation on a board that has them.

Tests on `ed61f5e` plus this doc: `python -m pytest -q models/cbb research/cbb* models/common tools`, 901 passed and 7 skipped.
