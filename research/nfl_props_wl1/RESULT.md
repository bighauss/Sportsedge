# WL1 result: recency workload model vs DK two-sided props. **FAIL** (PAPER / 0u, exploratory)

## Timeline
| Commit | Time (UTC) | What |
|---|---|---|
| `2b6fcb1b` | 2026-12-26 00:05:35 | Plan written |
| `d1b14b36` | 00:06:31 | Scorer frozen |
| — | — | Two crash fixes, no output produced: replay row keys `game_id`, `t_att`/`t_car`, unresolved ids |

Private per-row output: `wl1_result_LOCAL.json`, sha256 `47e78baefb3582cc…`. It contains prices and is not committed.

## Coverage
- 742 rows were in the file; 337 were out of scope (Anytime TD and ungraded).
- 405 rows included across 11 games. The capture holds 11 games, not 12.
- Excluded: 27 `NO_MATCH` and 1 `NOT_PROJECTED`.

## Primary test
- Blend = 0.25·model + 0.75·DK no-vig.
- Δ log loss (blend − market) = **−0.0051**, game-bootstrap 95% interval **[−0.0173, +0.0066]**.
- The upper bound is not below 0, so the verdict is **FAIL**.

## Secondary results (descriptive)
- **Model alone:** Δ log loss **+0.179**, much worse than DK.
- **Brier:** market 0.2481, blend 0.2456, model 0.2862.
- **Per market, model alone:** worse than DK in every market. The worst were Passing Yards (+1.17) and Pass Attempts (+0.40).
- **|model − market| ≥ 0.08 rule:** 295 rows, 154 wins, −2.52u, ROI −0.9%.

## Defect found
QB volume is allocated by each QB's prior share of team attempts. A QB who recently took over, or who returns, is projected with a fraction of a game:
- Cousins: 14.4 projected vs a line of 34.5
- Richardson: 0.8 vs 28.5
- Brissett: 17.5 vs 35.5

This model must not price QB props. Starter changes need the QB hold that U1 already enforces for inactives.

## Post-hoc sensitivity (not part of the plan)
Restricted to receiving and rushing markets (329 rows):
- Blend Δ log loss −0.0057, interval [−0.0164, +0.0052]: **still FAIL**.
- Model alone +0.100.
- Edge rule: 231 rows, 125 wins, +6.57u (+2.8%). That is not significant, and the subset was chosen after seeing results.

## Reading
- The workload model's accuracy gain against a uniform allocation (Dec 25 review) does **not** turn into information beyond DK's prices on these two slates.
- DK's lines already reflect recent usage.
- Nothing is adopted. The R2 card and props pricing are unchanged through Week 18.
