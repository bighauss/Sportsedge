# SportsEdge RUN IT v2.2 — current reconciliation (updated 2026-11-29)

**CURRENT (owner ruling 2026-11-29 06:41 CT, GitHub #57): NO per-game / per-event unit cap.** Same-game plays get a correlation-cluster label only, with no unit ceiling. The 2u/event cap selected on 2026-11-15 (`SPORTSEDGE_STRICT_V21_V22_20261115_R1`) is **SUPERSEDED and kept for audit only** (`HISTORICAL_STRICT_2U` in `research/risk/v22_configs.py`). This matches the original v2.2 addendum ("NO per-game unit cap; correlation labeling only") and the owner's Nov 12/15 rulings.

Two v2.2 policies are kept **separate and versioned**. They are never combined (`research/risk/v22_configs.py`, tests in `test_v22_configs.py`):

| | GENERAL_V22_20261115 | NFL_V22_20261123 (MARKET_ANCHORED) |
|---|---|---|
| Hold | model vs no-vig probability gap > 12 pp (raw or post-shrink) | spread/total model line > 6 **points** off DK |
| Flag | projection vs market > 3 pts | — |
| Applies to | all sports/markets | NFL spreads and totals only (not ML, not props) |
| Missing ratings half | p = 0.5·model + 0.5·no-vig before the blend, LOW confidence | — |
| Ranking | 30% model / 70% no-vig | 30% model / 70% no-vig |
| Long-dog ML ≥ +200 | max 0.25u diagnostic; release = PENDING_NEW_OWNER_CRITERION (CLV removed 2026-11-21, old condition unreachable) | — (general check applies) |
| Per-game cap | none | none |
| Approved stake | 0u | 0u |

`NFL_V22_20261123` ranks mostly by the market, so it is **MARKET_ANCHORED, not an independent forecast**. Promotion needs validation plus independent review. Everything stays **PAPER / 0u / NON_COUNTED**. The historical v2.2 order of operations and Gates A–E (linked below) still apply, except that the per-event cap is now none.

**Follow-up (separate PR):** `RISK_POLICY.md`, `docs/evidence/CARD_POLICY_VERSION_CONFLICT_HOLD.md` and the strict-overlay tests from commits e7b0f99 / 635b17c still assert 2u. Update them to this ruling. The v22-policy CI workflow also needs a line to run `research/risk/test_v22_configs.py` (this integration can't edit workflow files).

---

## Historical record (2026-11-15)

The previous full text of this file (2u strict-cap reconciliation, v2.2 order of operations, Gates A–E) is preserved unchanged in git history: [`docs/rules/RUN_IT_V2_2_ADOPTED_RECONCILIATION.md` @ f20484e](https://github.com/bighauss/Sportsedge/blob/f20484e850e0323b8c59eba5c8dbe3ab73dc0e28/docs/rules/RUN_IT_V2_2_ADOPTED_RECONCILIATION.md). Its v2.2 order of operations and Gates A–E still apply, except for the per-event cap, which is now none.
