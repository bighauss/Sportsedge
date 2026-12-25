# Review: NFL offline bundle of 2026-12-25, integrated over #834–#836 (PAPER / 0u)

Reviewed by Claude Code on 2026-12-25 UTC.
- Bundle: `SportsEdge-NFL-offline-review-20261225.zip`, sha256 `ca225c49b06de142…`.
- Integration branch: local `local/nfl-integ-834-836-20261225`, built from main `aa96f195` plus PR heads #834 `c35cd8eb`, #835 `b85740ee` and #836 `f0305be6`, then the bundle's `nfl-review.patch`.
- Not pushed: zero-cost hold.

## What reproduces
- **Bundle checks:** `python check.py` on the bundle as shipped gives 335 unittest + 47 direct checks, all passing (Python 3.13, NumPy 2.5).
- **Provenance:**
  - Every bundle file outside the patch is byte-identical to the stated base `4145643c` or to one of the three PR heads.
  - The tree equals the patch applied: `git apply -R --check` passes.
- **Player replay:**
  - `research.nfl_player_check.replay` on main's public `nfl/research/data/player_compact` (3 sha-pinned parts) reproduces `results.json` exactly.
  - No look-ahead: features come only from prior same-season team games, and the current week's box scores are added to history after scoring.
- **Monte Carlo repairs are real:** with #835's original `shared_joint_ledger.py`, the new audit and ledger tests give 4 failures and 3 errors out of 11. All pass with the patch. The repairs cover:
  - negative defensive TDs
  - stale or excess receiver count rows
  - priceable unassigned residuals
  - a player bound to both teams
  - cross-team seed independence

## Integration result
- **Conflicts:** one, in `research/nfl_drive_sim/README.md`. Main's current 0.12 gap-hold text was kept and #835's new audit section added.
- **Patch:** applies cleanly over the merged tree; the 16 patched files equal the bundle's.
- **Defect found:** `research/nfl_player_check/` uses relative imports but had no `__init__.py`. CI's per-directory `pytest research` would fail at collection. Fixed by adding an empty `__init__.py`.
- **Suites on the integrated tree:**

  | Suite | Passed | Skipped |
  |---|---|---|
  | `pytest models` | 1613 | 1 |
  | `pytest sportsedge` | 1330 | 2 |
  | `pytest research` | 1427 | 12 |
  | `pytest tools` | 317 | 0 |

- Frozen v5 sha256 `72ccaad7…` is unchanged. No official card weight or formula changes.

## What the evidence says
- **Player workload, against a uniform 8-game allocation:** lower mean absolute error (MAE) for targets and carries in every season 2023–2026, with week-bootstrap 95% intervals excluding 0.
  - The gain comes almost entirely from **recency weighting (0.8 decay)**.
  - The snap-trend term adds about nothing. In 2026 it adds +0.001 targets [−0.005, +0.006] and −0.008 carries [−0.016, +0.001]; earlier seasons show small gains.
  - This is projection accuracy only. It was never compared with a DK prop line.
- **Personnel adjustments** (Grok, 823 games, 2023–25): availability, usage redistribution and OL continuity each made team-score error worse (+0.05 to +0.15 on 7.48). Nothing to adopt.
- **Markets: 0 validated.**
  - On the Dec 20 board, 1,188 of 1,260 rows are one-sided DK ladders (NO_PRICE).
  - 72 rows (12 games × 6 game-line families) are paired, but the reader needs the original private CSV's sha256 and row numbers to link forecasts.
  - Even linked, one slate is a pipeline check, not evidence.
  - Earlier full-history checks (CAL-1, `a6ecf7fe`) found R2 at 49.1% ATS / 48.4% O/U vs the nflverse close on 2+ point disagreements: no edge.

## Status of the seven priorities
| # | Priority | State |
|---|---|---|
| 1 | Integrate #834–836 offline | Done locally (above). Needs governance manifests and owner go to push. |
| 2 | EPA to experimental runner | `models/nfl/epa_shadow.py`; tested on synthetic archive only; no authentic historical snapshots to compare with R2 |
| 3 | Personnel and usage vs player outcomes | Done: recency weighting helps accuracy; snap trend and personnel do not |
| 4 | Monte Carlo audit | Done for conservation and integrity; calibration of catches, TDs and tails not done |
| 5 | Every-market backtest vs private DK | Blocked: no two-sided historical DK prop captures with pregame forecasts |
| 6 | Metrics (Brier, log loss, ROI, drawdown, significance) | Implemented in `research/nfl_validation`; game lines only |
| 7 | Promote proven improvements | Nothing qualifies |

## Next steps that could produce evidence
1. Score the recency-weighted workload model against DK prop lines from the owner's screenshot archive. Only the shown "X+" rung is priced, so test the probability against the one-sided implied price with a stated vig assumption, and pre-register it.
2. Link the Dec 20 game-line pairs: the owner's private CSV plus the existing private forecasts (`nfl_20261220_run_0901CT.zip`) and grades. This is a pipeline smoke test.
3. Keep R2 pinned through Week 18. No promotion.
