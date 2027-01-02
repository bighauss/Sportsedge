# SportsEdge CBB v2 Candidate — Independent Review Packet (2027-01-02)

- **Branch:** `grok-audit/cbb-pro-model-20270102` (branched from `main` @ `fe7286bc`)
- **Status:** `UNVALIDATED_CANDIDATE_PAPER_0U` (no activation, no card use, builder never self-clears)
- **Frozen Files Verification:** Untouched (`models/cbb/sportsedge_cbb_model.py` `e5172772…`, `engine/sportsedge_v5.py` `72ccaad7…`; verified by unit test)
- **Spend:** `$0` (free/public hoopR/SportsDataverse parquets, prior-season Torvik CSVs, on-disk historical ESPN closing odds; zero Odds API calls)

---

## 1. External Ratings Point-in-Time Audit
- **Bart Torvik (`YYYY_team_results.csv`):** End-of-season CSVs for `2018–2026` are freely downloadable (HTTP 200). Using season `t-1`'s completed CSV as a **preseason prior** for season `t` is strictly point-in-time (zero look-ahead) and was included in ablation. **In-season** point-in-time Torvik archives are NOT freely accessible (`timemachine` returned HTTP 410 Gone; `trank.php` returned HTTP 405 Human Verification) and were **excluded**.
- **Massey Ratings:** Returned HTTP 403; no free point-in-time archive. **Excluded.**
- **Haslametrics:** Current-day ratings only; no free point-in-time historical archive. **Excluded.**
- **EvanMiya:** Current-day free tier only; historical point-in-time data paywalled. **Excluded.**
- **Leakage Guard:** `validate_external_ratings_no_leakage()` rejects any external rating with `as_of_utc >= tipoff_utc`.

---

## 2. Out-of-Sample Walk-Forward Results (2023–2026 D1-vs-D1 w/ Closing Odds)
Strict chronological expanding walk-forward (training strictly on seasons `2019..S-1`, evaluated on `S ∈ {2023, 2024, 2025, 2026}`).

| Market / Metric | n | CBB v2 | Frozen Proxy | Simple Baseline | Market Close | v2 − Frozen (95% CI) | v2 − Market (95% CI) |
|---|---:|---:|---:|---:|---:|---:|---:|
| **Margin MAE** | 22,952 | **9.0863** | 9.7778 | 9.3685 | 8.8669 | **-0.6915** [-0.7493, -0.6314] | +0.2194 [+0.1817, +0.2577] |
| **Margin RMSE** | 22,952 | **11.5177** | 12.5323 | 11.9606 | 11.2313 | -1.0146 | +0.2864 |
| **Total MAE** | 22,951 | **13.2204** | 13.2939 | 13.2862 | 12.9807 | **-0.0735** [-0.1034, -0.0464] | +0.2398 [+0.1978, +0.2803] |
| **Total RMSE** | 22,951 | **16.8239** | 16.9048 | 16.9166 | 16.5211 | -0.0809 | +0.3028 |
| **ML Brier** | 22,380 | **0.18488** | 0.19313 | 0.18726 | 0.18067 | **-0.0083** [-0.0095, -0.0071] | +0.0042 [+0.0032, +0.0051] |
| **ML Log Loss** | 22,380 | **0.54519** | 0.56960 | 0.55320 | 0.53525 | -0.02441 | +0.00994 |
| **1H Margin MAE (2026 OOS)** | 5,752 | **7.4291** | 7.8117 | — | — | **-0.3826** | — |
| **1H Total MAE (2026 OOS)** | 5,752 | **8.1856** | 8.2426 | — | — | **-0.0570** | — |

### Season-by-Season OOS Breakdown
| Season | n | v2 Margin MAE | Frozen Margin MAE | Market Margin MAE | v2 Total MAE | Frozen Total MAE | Market Total MAE |
|---|---:|---:|---:|---:|---:|---:|---:|
| 2023 | 5,716 | 9.0515 | 9.5712 | 8.9040 | 13.1009 | 13.1417 | 12.9819 |
| 2024 | 5,724 | 9.0169 | 9.7707 | 8.8394 | 13.1598 | 13.2289 | 12.9045 |
| 2025 | 5,764 | 9.0343 | 9.8054 | 8.7897 | 12.9170 | 12.9814 | 12.6638 |
| 2026 | 5,748 | 9.2422 | 9.9627 | 8.9346 | 13.7040 | 13.8234 | 13.3730 |

### ATS & Totals Hit Rates vs Closing Line (2023–2026, non-push)
- **ATS vs Close:** v2 all games `51.15%` (n=22,774) vs Frozen `50.59%`; `|edge| >= 3` -> `52.36%` (n=5,815); `|edge| >= 5` -> `54.04%` (n=1,978).
- **Totals vs Close:** v2 all games `50.13%` (n=22,860) vs Frozen `50.12%`; `|edge| >= 3` -> `50.15%` (n=7,135); `|edge| >= 5` -> `50.75%` (n=2,536).

### ML Calibration by Decile (2023–2026, n=22,380)
| Bucket | n | Pred Mean | Actual Win Rate | Gap |
|---|---:|---:|---:|---:|
| 0.0–0.1 | 236 | 0.0716 | 0.0508 | -0.0208 |
| 0.1–0.2 | 765 | 0.1564 | 0.1686 | +0.0122 |
| 0.2–0.3 | 1,279 | 0.2529 | 0.2768 | +0.0239 |
| 0.3–0.4 | 1,765 | 0.3515 | 0.3677 | +0.0162 |
| 0.4–0.5 | 2,395 | 0.4528 | 0.4793 | +0.0265 |
| 0.5–0.6 | 2,853 | 0.5516 | 0.5612 | +0.0096 |
| 0.6–0.7 | 3,193 | 0.6512 | 0.6420 | -0.0092 |
| 0.7–0.8 | 3,570 | 0.7503 | 0.7255 | -0.0248 |
| 0.8–0.9 | 3,705 | 0.8511 | 0.8421 | -0.0090 |
| 0.9–1.0 | 2,619 | 0.9376 | 0.9515 | +0.0139 |

---

## 3. Feature Family Ablation (Kept vs Rejected)
Greedy forward selection requiring `>= 0.005` OOS MAE improvement:
- **Margin Model — KEPT:** `eff_tempo`, `venue_hca` (base, MAE 9.1555), `matchup_style` (-0.0353), `player_roster` (-0.0139), `rest_travel` (-0.0067).
- **Margin Model — REJECTED:** `shooting_3p` (-0.0022 after matchup_style), `four_factors` (-0.0004), `prior_torvik` (-0.0040, already partially embedded in offseason efficiency anchor), `consistency_momentum` (-0.0012).
- **Total Model — KEPT:** `eff_tempo` + `lg_total_running`, `venue_hca` (base, MAE 13.2861), `four_factors` (-0.0231), `player_roster` (-0.0134).
- **Total Model — REJECTED:** `matchup_style` (+0.0005), `rest_travel` (-0.0025), `prior_torvik` (-0.0012), `consistency_momentum` (+0.0012), `shooting_3p` (+0.1413).

---

## 4. Untouched 2026–27 Final Holdout (`2026-11-01` to `2027-01-01`, n = 2,408 D1 games)
Trained strictly on seasons `<= 2026`, evaluated once on 2026–27:
- **Margin MAE:** v2 **10.0734** vs Frozen 12.0049 (**-1.932 pts**) vs Baseline 11.0229 (**-0.950 pts**)
- **Total MAE:** v2 **13.5150** vs Frozen 13.7801 (**-0.265 pts**) vs Baseline 13.6916 (**-0.177 pts**)
- **Total Bias:** v2 **-0.2165 pts** vs Frozen -2.6454 pts (scoring-inflation fix eliminated >90% of the Under bias)
- **ML Brier:** v2 **0.15828** vs Frozen 0.16750 vs Baseline 0.16024
- **1H Margin MAE:** v2 **7.7376** vs Frozen 8.7824 (**-1.045 pts**)
- **1H Total MAE:** v2 **8.3218** vs Frozen 8.4985 (**-0.177 pts**)

*(Note: 2026–27 closing odds are not in the on-disk ESPN archive and no live odds API was called, so 2026–27 holdout is evaluated on outcome accuracy/calibration rather than vs close.)*

---

## 5. Break-It & Adversarial Checks
- **Unit & Leakage Tests:** 7/7 passed (`models.cbb_v2.test_cbb_v2`), including bit-identical future-perturbation test (`rtol=0, atol=0`), external ratings timestamp leakage guard, and frozen-file SHA-256 verification.
- **Shuffled-Label Test (2026):** Passed — shuffling training targets degrades 2026 Margin MAE from `9.2406 -> 11.5882` and Total MAE from `13.7036 -> 15.9358`.
- **Late-Scratch Replay (2027-01-01, Drake @ Murray State):** Passed — scratching Murray State's top player (Roman Domon, 31.9 mpg, 0.491 GS/min) shifts projected margin `-2.38 pts` (`+15.52 -> +13.15`) and home win probability `92.19% -> 88.69%`.
- **Monte Carlo Convergence:** Verified across `10k, 50k, 100k, 250k` sims (mean margin converges within `±0.05 pts`, win prob within `±0.002`, OT prob ~3.2% at -5.5 / ~5.5% at PK).
- **Bias Slices (2023–26):** Home mean error `-0.0221 pts`, Neutral `-0.2744 pts`; Late-season Jan–Apr Margin MAE `8.7960` vs Market Close `8.6813` (+0.115 pts); Early-season Nov–Dec `9.5540` vs Market `9.1659` (+0.388 pts).

---

## 6. Honest Caveats
1. **Still trails the closing market:** v2 closes >75% of the gap between Frozen and Market Close on spreads (`9.78 -> 9.09` vs `8.87`), and is within `0.115 pts` of close in Jan–Apr, but does NOT beat the closing line overall.
2. **Totals remain near coin-flip vs close:** `50.13%` all games / `50.75%` at `|edge| >= 5`, below the 52.38% -110 break-even.
3. **Early-season gap (+0.39 pts vs close in Nov–Dec):** Without point-in-time recruiting/freshman ratings and pre-tip injury announcements, early-season transfers and freshmen carry higher uncertainty.
4. **No live injury feed in historical backtest:** Historical player availability uses prior 3-game rotation attendance (strictly point-in-time, no lineup look-ahead), whereas closing lines incorporate pre-tip injury reports.
5. **1H market lines not in archive:** 1H margin and 1H total models are validated against actual 1H scores (2026 OOS & 2027 holdout) and beat Frozen, but have no historical 1H closing lines on disk.
6. **Unvalidated candidate:** Requires independent review by Integration Auditor and Claude; no activation or card use without owner sign-off.
