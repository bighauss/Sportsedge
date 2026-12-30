# V3 Result: CPOE and Fourth-Down Terms (research only, PAPER / 0u, NON_COUNTED)

- **Date:** 2026-12-30 (CT)
- **Preregistration:** `research/nfl_pbp_features/PREREG_V3_cpoe_fourth.md` (binding Dev commit `aa2612708e5eed9aeb8a1a50e5ed3e25dceb1dc1`, committed before confirmation run)
- **Runner & Tests:** `research/nfl_pbp_features/v3.py`, `research/nfl_pbp_features/test_v3.py`
- **Input Manifest (PIT SHA-256 receipts):** `research/nfl_pbp_features/MANIFEST_V3.json` (free public nflverse PBP 2017–2026 + `games.csv`, CC-BY 4.0, $0 spend, no odds, no DraftKings)
- **Frozen Model Status:** `models/nfl/runit_nfl.py` (R2) is **untouched** and remains frozen through Week 18.
- **Verdict:** **FAIL — 0 of 4 confirmation specs pass adoption gates. Research-only; DO NOT PROMOTE. No retry on these games.**

## 1. Dev (choice): 2019–2024 (n = 1,675 games, features from 2017–2024, 100.0% coverage)
Artifact: `research/nfl_pbp_features/results_dev_v3.json`

| Config | Stat | Window | k | Team MAE Δ (R2 − cand) | 95% CI | Margin Δ | Total Δ | Chosen |
|---|---|---:|---:|---:|---|---:|---:|---|
| `C1_w10_k150` | `cpoe_off` | 10 | 150 | +0.0011 | [-0.0137, +0.0167] | +0.0169 | -0.0136 | |
| `C1_w10_k300` | `cpoe_off` | 10 | 300 | +0.0008 | [-0.0137, +0.0164] | +0.0167 | -0.0138 | |
| `C1_w32_k150` | `cpoe_off` | 32 | 150 | +0.0204 | [+0.0055, +0.0362] | +0.0326 | +0.0081 | |
| `C1_w32_k300` | `cpoe_off` | 32 | 300 | +0.0207 | [+0.0052, +0.0366] | +0.0326 | +0.0078 | **Yes (C1)** |
| `F1_w10_k15` | `go_rate_off` | 10 | 15 | -0.0067 | [-0.0139, +0.0006] | -0.0073 | -0.0166 | |
| `F1_w10_k30` | `go_rate_off` | 10 | 30 | -0.0064 | [-0.0140, +0.0012] | -0.0069 | -0.0189 | |
| `F1_w32_k15` | `go_rate_off` | 32 | 15 | +0.0002 | [-0.0074, +0.0087] | -0.0025 | -0.0052 | |
| `F1_w32_k30` | `go_rate_off` | 32 | 30 | +0.0003 | [-0.0076, +0.0091] | -0.0024 | -0.0060 | **Yes (F1)** |
| `F2_w10_k15` | `fourth_conv_off` | 10 | 15 | -0.0049 | [-0.0140, +0.0045] | -0.0032 | -0.0141 | |
| `F2_w10_k30` | `fourth_conv_off` | 10 | 30 | -0.0048 | [-0.0138, +0.0044] | -0.0025 | -0.0153 | |
| `F2_w32_k15` | `fourth_conv_off` | 32 | 15 | +0.0077 | [-0.0034, +0.0187] | +0.0201 | -0.0065 | **Yes (F2)** |
| `F2_w32_k30` | `fourth_conv_off` | 32 | 30 | +0.0072 | [-0.0039, +0.0183] | +0.0203 | -0.0082 | |
| `COMBINED_DEV` | `C1+F1+F2` | chosen | chosen | +0.0227 | [+0.0020, +0.0434] | +0.0376 | -0.0048 | |

## 2. Confirmation (primary, one run): 2025 REG + 2026 REG Weeks 1–15 (n = 496 games, 100.0% coverage)
Artifact: `research/nfl_pbp_features/results_confirm_v3.json`  
Inference: Game-clustered bootstrap B = 2,000, seed 20261226, Holm-Bonferroni across 4 specs.  
Note: Outcomes of these 496 games were seen in earlier studies (V1/V2), though never with CPOE or 4th-down terms; that makes this a weaker holdout than unseen games.

| Spec | R2 Team MAE | Cand Team MAE | Team MAE Δ | 95% CI | Raw p | Holm p | Margin Δ | Total Δ | Adopt Candidate |
|---|---:|---:|---:|---|---:|---:|---:|---:|---|
| `C1` (`cpoe_off`, w=32, k=300) | 7.5790 | 7.5844 | -0.0054 | [-0.0310, +0.0192] | 0.6790 | 1.0000 | +0.0145 | +0.0166 | **No** |
| `F1` (`go_rate_off`, w=32, k=30) | 7.5790 | 7.5802 | -0.0013 | [-0.0277, +0.0254] | 0.9340 | 1.0000 | +0.0059 | +0.0230 | **No** |
| `F2` (`fourth_conv_off`, w=32, k=15) | 7.5790 | 7.5726 | +0.0064 | [-0.0319, +0.0447] | 0.7750 | 1.0000 | +0.0770 | -0.0364 | **No** |
| `COMBINED` (`C1+F1+F2`) | 7.5790 | 7.5793 | -0.0003 | [-0.0523, +0.0512] | 0.9680 | 1.0000 | +0.0734 | -0.0077 | **No** |

## 3. Prospective Secondary (reported only, never used to adopt): 2026 REG Week 16 (n = 16 games, 100.0% coverage)
Artifact: `research/nfl_pbp_features/results_prospective_v3.json`

| Spec | R2 Team MAE | Cand Team MAE | Team MAE Δ | 95% CI | Margin Δ | Total Δ |
|---|---:|---:|---:|---|---:|---:|
| `C1` | 7.0368 | 7.0259 | +0.0109 | [-0.0532, +0.0734] | +0.0071 | +0.0911 |
| `F1` | 7.0368 | 7.1468 | -0.1100 | [-0.2364, +0.0049] | -0.0023 | -0.0689 |
| `F2` | 7.0368 | 7.0427 | -0.0059 | [-0.1711, +0.1827] | -0.0645 | +0.1090 |
| `COMBINED` | 7.0368 | 7.1774 | -0.1407 | [-0.3281, +0.0549] | -0.0132 | -0.0428 |

## 4. Conclusion
As predicted in `DIAGNOSIS.md` and `PREREG_V3_cpoe_fourth.md`, adding nflverse CPOE (`cpoe_off`), 4th-down go-for-it rate (`go_rate_off`), or 4th-down conversion rate (`fourth_conv_off`) on top of R2's point-in-time team-score ridge model does not yield a statistically significant team-score MAE gain on confirmation (all four Holm-adjusted p-values = 1.0000; 95% CIs straddle zero). All three terms stay research-only; R2 remains untouched.
