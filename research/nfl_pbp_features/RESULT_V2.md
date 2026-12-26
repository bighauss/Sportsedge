# Result V2: repaired PBP specs on the fresh 2026 holdout (PAPER / 0u, projection accuracy only)

**Verdict: FAIL. Not adopted.** Neither repaired spec showed a team-score MAE improvement
that can be told apart from zero on 2026 weeks 1–15.
- **S1** points the right way, Δ = +0.022 points, but its 95% CI is [−0.028, +0.071] and its
  Holm p is 0.76.
- **S2** gives Δ = +0.007 [−0.061, +0.076], Holm p 0.79.

As preregistered, there is no iteration on 2026. R2 and `runit_nfl.py` are unchanged. This
makes no claim about betting edge.

## Timeline (UTC, 2026-12-26)
| Step | Commit | Time |
|---|---|---|
| Diagnosis + PREREG_V2 committed (no 2026 PBP yet) | `41fd157` | 00:57:21 |
| 2026 PBP downloaded and sha256 pinned (`MANIFEST_V2.json`) | — | 00:57:25 |
| Holdout runner committed (not yet run) | `70e5feb` | 00:57:40 |
| Holdout run, once | — | 00:57:49 to 00:57:50 |

- 2026 PBP: `play_by_play_2026.parquet`, 17,857,451 bytes, sha256
  `99e8a1cf2198d717b1da318e28d215a08ef68453b50d51190de4ab1472f6bba1`.
- The 2019–2025 PBP and `games.csv` are pinned in `MANIFEST.json`.
- The run covered 224 completed REG games in weeks 1–15. Feature coverage was 1.0.
- No deviations from PREREG_V2.

## Holdout 2026, weeks 1–15 (n = 224 games, 448 team scores)
Δ = MAE(R2) − MAE(spec), so positive means better. CIs come from a game-clustered
bootstrap, B = 2000.

| Spec | Team-score MAE R2 → spec | Δ team [95% CI] | Holm p | Δ margin [CI] | Δ total [CI] | Adopt |
|---|---|---|---|---|---|---|
| S1: model-free early-down SR, offense, 32 games, r = 100 | 7.681 → 7.659 | +0.022 [−0.028, +0.071] | 0.76 | +0.072 [−0.032, +0.172] | −0.027 [−0.128, +0.070] | no |
| S2: offense composite (SR + pass-expl + RZ TD), 10 games, r = 100 | 7.681 → 7.674 | +0.007 [−0.061, +0.076] | 0.79 | +0.068 [−0.088, +0.233] | −0.099 [−0.250, +0.049] | no |

R2's margin MAE is 9.797 and its total MAE is 11.076.

## Reading
- **The repair did its job.** V1's candidates were slightly *worse* than R2. Both V2 specs
  now point the right way, and S1's +0.022 roughly matches its dev estimate (+0.019) and
  2025 (+0.020).
- **The size is what DIAGNOSIS.md predicted:** about 0.02 points per team score. That is
  far below what 224 games can resolve (CI half-width about ±0.05).
- **Margin vs total.** Both specs improve margin a little and hurt total. This matches
  diagnosis (d): early-down efficiency is relative information. Neither is significant.
- **Not established.** None of this shows that the features help. At most the evidence is
  consistent with a very small benefit, which this design cannot confirm.
- **What it would take.** A credible test of an effect this small needs several seasons of
  fresh prospective games, or a margin-only preregistration. Either would be a new study,
  not a retry on 2026.

## Files
- `DIAGNOSIS.md`: diagnosis on 2019–2025. Outputs are `diagnosis.json` and
  `diagnosis_extra.json`. `diagnosis_2025_chosen.json` came from a one-off call of
  `v2.evaluate_spec` on 2025 for S1 and S2.
- `PREREG_V2.md`: the fixed specs and decision rule.
- `v2.py`: diagnosis and the `TermModel` with per-term ridge.
- `holdout_v2.py`: the 2026 runner. Output is `results_holdout_v2.json`.
- `test_v2.py`: tests, including a model-free-feature leakage test. Also checks that
  level terms reproduce V1 and that an infinite term ridge reduces to R2.
- Reproduce with `python3 v2.py holdout DATA_DIR results_holdout_v2.json`. DATA_DIR must
  hold every file in both manifests.
