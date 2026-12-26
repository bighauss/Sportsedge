# HCA-J Stage 1 design screen: result (PAPER / 0u)

The preregistration (`PREREG_hca_j.md`, commit 14e7474c) was committed before this was run. Inputs are the Dec 19 private CBBD captures, re-fetched with the D1 windowed capture. Only the hashes are public.

**D1 effect on inputs:**
- Finals without possessions: **978 → 11**.
- Current-model HCA: **5.24 (n 937) → 4.94 (n 1,670)** once December games are included.

| Fold (test from) | Train / test | A: HCA, slope 1 | HCA-J: b, h | Margin MAE A → HCA-J | RMSE A → HCA-J |
|---|---|---|---|---|---|
| Dec 1 | 1,288 / 312 | 5.10 | 1.245, 3.24 | 8.133 → 7.751 | 10.120 → 9.687 |
| Dec 8 | 1,600 / 243 | 4.77 | 1.252, 3.08 | 8.392 → 7.903 | 10.410 → 9.901 |
| Dec 15 | 1,843 / 135 | 4.93 | 1.259, 3.24 | 8.382 → 8.056 | 10.289 → 9.875 |

**Pooled paired MAE gain:** +0.409 pts over 690 games and 19 dates. 95% date-clustered CI **[0.246, 0.593]**.

**SCREEN: PASS.**

**Caveats** (why this is a screen, not a confirmation):
- The ratings snapshot is from Dec 19, so it is in-sample for the test games.
- There is no DK comparison in Stage 1.
- HCA-J's fitted slope is stable across folds (b ≈ 1.25, h ≈ 3.1–3.2). The neutral-site signed error in the Dec 15 fold (+6) is large for both models; that is a separate item and is not tuned here.

**Next:** Stage 2 forward confirmation against A and the DK no-vig spread, with at least 60 gradable games, before any card change. The status is **EXPERIMENTAL**, not validated.
