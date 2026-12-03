# E1–E5 results, exactly as pre-registered (PREREGISTRATION.md was committed first, dfe9c6d)
Dev only. MAE of the margin (or total). Paired day-block 95% CI, 2000 reps. Output: `results/ablations_e1_e5_dev.json`.

| exp | S1 2025-26 DK Dec15+ (MAE) | Ek−B0 CI | Ek−v2.3ckpt CI | Ek−DK CI | S2 early DK | S3 2024-25 ESPN BET | verdict |
|---|---|---|---|---|---|---|---|
| E1 player value (Δ roster BPM) | n=3,876: E1 8.7564 · B0 8.7656 · ckpt 8.7793 · **DK 8.7603** | [−0.0188, −0.0007] | [−0.0420, −0.0057] | [−0.0143, +0.0052] | 9.3153 vs DK 9.3105 | 8.6462 vs ESPN BET 8.6337 | **REJECT** (does not beat DK significantly) |
| E2 roster continuity | E2 8.7651 · DK 8.7603 | [−0.0092, +0.0087] | [−0.0301, +0.0010] | [−0.0056, +0.0156] | 9.3194 vs 9.3105 | 8.6520 vs 8.6337 | **REJECT** |
| E3 opp-adjusted efficiency | n=3,896: E3 8.7687 · DK 8.7582 | [+0.0007, +0.0101] (worse) | [−0.0206, +0.0031] | [+0.0042, +0.0175] (worse) | 9.3128 vs 9.3152 | 8.6470 vs 8.6291 | **REJECT** |
| E4 pace × efficiency total | E4 13.4072 · DK 13.3904 | [−0.0046, +0.0049] | [−0.0166, +0.0212] | [−0.0071, +0.0411] | 13.1866 vs 13.1555 | 12.7875 vs 12.7694 | **REJECT** |
| E5 early HB shrinkage (S2 only) | — | S2: [−0.0250, +0.0177] | [−0.0370, +0.0746] | [−0.0202, +0.0719] | E5 9.3406 · B0′ 9.3436 · ckpt 9.3216 · DK 9.3152 | — | **REJECT** |

* E1 is the only input that improves on both B0 and the v2.3 checkpoint with CIs excluding 0. Its S1 MAE (8.7564) is numerically below DK (8.7603), but the Ek−DK CI includes 0, so it fails the pre-registered rule and is **rejected**. It is not tuned further. It may only be re-examined prospectively, on new games captured after a freeze.
* E3/E4 also repeat the earlier v2.2 finding that tempo/efficiency inputs do not help: E3 is significantly worse than B0.
* Data caveats:
  * The roster snapshots (E1/E2) have no capture timestamp.
  * BPM comes from sportsdataverse `mbb_player_value` (MIT).
  * B0′ in E5 is refit within the season, exactly like E5, as a control.
