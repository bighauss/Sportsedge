# MA1 — MLB props anchored on the DraftKings line (PAPER / 0u / NON_COUNTED)

Pre-registered in 8f8d224 before any run. p = sigmoid(logit(p_DK) + beta_m * (logit(p_model) - logit(p_DK))), beta per
market fitted walk-forward on prior days only with a ridge toward 0 (pure DK). Window: PropLine DK closes Sep 15-27 2026,
the only valid timestamped DK MLB prop data in the registry. Aggregates and the full beta path: `ma1_results.json`.

## Verdict: REJECT (null). Anchoring removes MK1's losses but adds nothing over DK.
| market (close) | n | log loss MA1 | log loss DK | MA1 - DK (95% CI, day blocks) | paper bets |
|---|---|---|---|---|---|
| pitcher strikeouts | 307 | 0.68453 | 0.68597 | -0.00144 [-0.00317, +0.00004] | 7 (fewer than 5 betting days, no CI) |
| batter hits | 2,996 | 0.66758 | 0.66771 | -0.00014 [-0.00064, +0.00046] | 8 (no CI) |
| batter total bases | 704 | 0.67498 | 0.67488 | +0.00010 [-0.00009, +0.00036] | 0 |
| pooled | 4,007 | 0.67018 | 0.67037 | -0.00019 [-0.00056, +0.00026] | 15, ROI +3.5% [-38.8%, +54.9%] |
Opening quotes (secondary): pooled -0.00021 [-0.00055, +0.00017].

Beta path (final day): strikeouts -0.14, hits +0.18, total bases -0.01. The strikeout beta is *negative*: when K1
disagrees with DK, the outcome moves the other way, matching MK1's calibration slope of -0.09. Hits carry a small
positive signal, too small to clear the 3pp betting threshold more than 8 times. The strikeout CI nearly excludes 0, but
it comes from a sign-flipped (fade-the-model) beta on 12 days and the pre-registered criterion fails. A null is a null.

Next valid test needs forward DK captures (owner quota approval pending); no earlier timestamped window exists.
