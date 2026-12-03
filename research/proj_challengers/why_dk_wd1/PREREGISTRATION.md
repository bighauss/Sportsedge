# WD1: why DraftKings beats our prop projections. Pre-registration (committed and pushed before any run)

PAPER / 0u / NON_COUNTED. This is a diagnostic study, not a candidate model. Nothing is promoted from it.
It does not reuse any rejected experiment as a candidate. MA1, the walk-forward β anchor that was rejected, is **not** re-fit as a model here.
No CBB data is used, so the spent CBB holdout (2026-11-10..12-01) is not touched.

## Data (fixed before running)
- **MLB.** These are the DK pairs that MA1's `pairs()` builds from the PropLine Kaggle props, read from the **rebuilt** file at
  `odds_data_rebuild_20261203/normalized/propline_props_kaggle.parquet`. The rebuild relabels the sport; the MLB rows are selected by source_file, so they are the same rows.
  - The model probability is `k1.p_over(pmf, line)`, using the frozen-by-us K1/HB1 window pmfs (`out/k1b/k1_window_pmfs.pkl`, `out/hb1/hb1_window_pmfs.pkl`).
  - Markets: pitcher_strikeouts, batter_hits, batter_total_bases.
  - Primary kind: close (verified_pregame_timestamp). Open is secondary.
- **NFL.** These are the NP2 Test-B DK close pairs (p_np2, p_p1, p_dk). There are only 2 week blocks, so NFL results use the pair-level bootstrap only and are descriptive.
- Sanity requirement: the MLB close census must equal MA1's close census. If it does not, stop and report.

## Analyses (all fixed now; bins = 10 equal-count; bootstrap = day blocks, 2,000 reps, seed 20261203, min_blocks 5)
- **A. Murphy Brier decomposition.** Compute REL, RES and UNC for the model and for DK, per market and pooled. Report ΔREL = REL_model − REL_dk and ΔRES = RES_model − RES_dk with bootstrap CIs.
  - Reading: if the ΔRES CI is < 0, the deficit is **information**, which recalibration cannot fix.
  - If the ΔREL CI is > 0, the model is **miscalibrated**.
- **B. Walk-forward recalibration.** Fit Platt `y ~ a + b·logit(p_model)` per market, using only pairs from strictly earlier days. If there are fewer than 200 prior pairs, use the identity. Ridge 1e-3, Newton, 50 iterations.
  - Report LL(recal) − LL(raw) and LL(recal) − LL(DK), each with a CI.
  - Success for "the gap is calibration": the CI of LL(recal) − LL(DK) includes or is below 0.
- **C. Disagreement terciles.** Split pooled close pairs into terciles of |p_model − p_dk|, with cut points from the pooled sample. Report LL(model) − LL(DK) per tercile.
  - This answers whether we lose mostly where we disagree most.
- **D. Distribution width (MLB, all K1/HB1 window rows, not only DK-matched).**
  - Dispersion ratio = mean((y − μ_pmf)²) / mean(Var_pmf), per stat. Above 1 means the pmf is too narrow; below 1 means too wide.
  - DK-matched mean bias: mean(p) − mean(y) for the model and for DK.
  - Mean (μ_pmf − DK line) for close pairs.
- **E. Feature ablation of K1.** Deferred to WD2 because it needs a K1 re-run. It is declared here so it cannot be invented after the fact.

## No tuning
The only fitted parameters are the walk-forward Platt a and b in B, and those use strictly earlier days only.
The bins, thresholds, seed and file paths above are fixed. The results will be reported whatever they show, null results included.
