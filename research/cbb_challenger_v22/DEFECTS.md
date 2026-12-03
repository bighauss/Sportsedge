# CBB challenger — defect register (research branch, 2026-12-02 CST)

Status legend: FIXED (regression test) / MITIGATED / OPEN / DATA-GAP. All work PAPER / 0u / NON_COUNTED.

| ID | Defect | Evidence | Status | Test |
|---|---|---|---|---|
| D1 | Home-court inflated by early-season buy games + over-shrinkage; lambda grid clipped at 5 | Val margin bias +4.9 → +0.48 | FIXED (c1168e4) | test_score_walkforward_audit.py |
| D2 | Neutral-site totals over-predicted | +3.2/+4.6 → +0.39/+1.21 (dev) | FIXED (2cc68e9) | test_challenger_v2.py::test_d2 |
| D3 | Over-dispersed predicted totals/margins | quintile bias ±4–8 → within ±1.1 (dev full windows) | FIXED (2cc68e9) | test_d3 |
| D4 | Same ridge lambda with/without prior season | 2024-25 degraded | FIXED (2cc68e9) | test_d4 |
| D5 | ESPN archive spread favourite contradicts ML favourite | ESPN BET 2024-25: 94; DK 2025-26: 14; DK 2026-27: 8 | FIXED (guard drops rows) | test_challenger_v22.py::test_d5 |
| D6 | Neutral-site favourite inflation | dev E: away-fav 1.72→1.09, home-fav 1.65→1.24; B home-fav 1.82→1.69, away-fav 0.42→−0.45; A away-fav 1.33→1.59 (worse, n≈65) | MITIGATED (group recal); spent holdout showed +5.0 (not re-tested) | test_d6 |
| D7 | Early-season total dispersion | dev E quintile1 −3.22→−2.01 but quintile5 +1.36→+1.66; early-game total MAE 14.253→14.258 | OPEN (no net improvement) | — |
| D8 | v2.2 group recal dropped neutral total offset for unpopulated groups | found in dev ablation | FIXED (022c746) | test_d8 |
| D9 | Inflated EV: model EV 10–20%+ buckets realise −5% to −20% ROI at actual closes; realised win rate tracks no-vig market, not model | eval_v22_dev.json ml/spread/total_ev_buckets | MITIGATED: market-anchor weight chosen on 2024-25 = 0.0 → no model edge is emitted | test_d9 |
| D10 | Independent model worse than DK close on every metric (margin/total/team-total MAE, ML Brier/log loss) | dev B: margin MAE 9.03 vs 8.76; total 13.74 vs 13.39; ML Brier 0.1964 vs 0.1905 | OPEN — core accuracy gap | — |
| D11 | ESPN odds archive has no timestamps; objects carry post-game settlement fields; 'close' provenance unverifiable | espn_odds_audit_result.json | DATA-GAP; prospective capture (our own timestamp < tip) started | — |
| D12 | No free 1H or team-total market lines in ESPN odds API | API items contain only full-game spread/total/ML | DATA-GAP (team totals benchmarked vs market-implied (T±S)/2 instead) | — |
| D13 | Returning production / roster turnover: no authenticated free player-continuity snapshots available | models/cbb/cbb_roster_continuity.py requires authenticated snapshots | DATA-GAP → PARTLY RESOLVED 2026-12-02: sportsdataverse-data (MIT) gives ESPN player box + roster snapshots (577 teams; the roster snapshot has no capture timestamp). Continuity (E2) and player value (E1) tested: both REJECTED (see research/cbb_ablations_v24) | test_hb_ratings.py |
| D14 | Travel uses state-centroid proxy, not real distances | augment.py | DATA-GAP (feature failed ablation anyway) | — |
| D15 | Prospective capture trains on data through 2026-12-01 only; Dec 3 captures ~20h before tip (early line, not close) | capture files | FIXED in v2.3 (refresh + CT day boundary); capture timing (early line) still documented | test_v23.py |
| D16 | Independent first-half model worse than scaled full-game | holdout 1H margin MAE 9.29 vs 8.65 | FIXED by policy: use FG-scaled 1H | — |
| D17 | Prospective grading queried only the UTC tip-date scoreboard, so US-evening tips (after 00:00Z) were never graded | 401921879 tip 03:30Z is on the 12-02 ESPN board | FIXED (577f5cc) | test_v23.py::test_d17 |
| D18 | Model-EV ML plays use the raw model probability, so ranking by EV selects noise (20%+ bucket: model 0.35–0.36 vs won 0.235; disagreement coef +0.02/−0.13) | research/cbb_ml_edge_diagnosis | FIXED in research code (market-recalibrated probability fitted on prior data → 0 plays at ≥5% EV); same principle as D9 | test_ml_edge_diagnosis.py |
| D19 | #645 price parser: unbounded ASCII digit run → int() ValueError (>4300 digits) escapes the Pass quarantine | ChatGPT #57 comment 7367072219; reproduced on 2daf7a1 | FIXED (#645 a9be53b; also on a branch rebased onto #635: grok-audit/price-parser-on-635-20261202 2cd7101) | models/cbb/test_price_parser_ascii_only.py |
| D20 | ESPN odds have no timestamps (close not verified pregame) | — | MITIGATED: ESPN DK close vs timestamped DK pre-commence snapshots (JDSB123/The Odds API, median ~5 min before tip; n=1,381 2025-26): identical 89.0%, within 1 pt 98.8%, mean abs diff 0.13 | research/cbb_market_specific |
| D21 | First-half and team-total markets had no lines (DATA-GAP) | — | PARTLY RESOLVED: DK 1H spread/total snapshots for 2024-25 (n=3,857) and 2025-26 to Jan 6 (n=1,672) via JDSB123 (no licence; local research only, not redistributed). Team totals: still no posted lines, only market-implied | research/cbb_market_specific |
| D22 | CI (reconciled with issue comment 7367582998): some governance workflow runs on the exact heads end in `startup_failure` with **0 jobs** (#635 12d10f4: run 47030463005; #645 a9be53b: runs 47031825853, 47031787398). The same #635 head also has run 46810275636 = success (2 jobs). Per-head tally: #635 25 success / 1 startup_failure; #645 25 success / 2 startup_failure. Because no job ever started, this is NOT a Python, test or manifest failure. Root cause (workflow/Actions startup) is unresolved. My earlier wording ('the trusted manifest job never executes in CI') was too broad and is corrected here | gh run view / gh api runs/{id}/jobs | OPEN (repo workflow; reported, not changed) | — |

Ablations (vs v2.2 base, pooled dev A+B+E, paired day-block bootstrap, 95% CI): rest, b2b, travel, in-state neutral,
tempo: no metric improved with CI excluding zero → removed. Team-specific HCA: significantly WORSE (margin MAE +0.027,
Brier +0.0008) → removed. Opponent strength is inherent in the ratings; dynamic HCA = team HCA (failed).
