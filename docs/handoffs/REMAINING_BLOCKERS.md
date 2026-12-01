# Remaining Blockers — 2026-11-30 21:01 CT

PAPER / 0u. No production promotion.

1. **Settlement stack (#574/#577/#579)** — dirty; requires rebase onto current main, CI confirmation on new head, independent review of DNP=VOID / no team-total props, then ledger wiring decision.
2. **Selection-bias repairs (#625 NFL / #626 CFB)** — code-reviewed and confirmed. Pending exact-head test execution and fresh historical reruns to produce corrected accuracy metrics. Prior results superseded.
3. **Independent baselines (#616/#618/#617)** — research implemented; need public self-test fixtures for CI and explicit leakage checklists.
4. **Prop variance stacks** — multiple overlapping drafts; consolidation or independent evaluation after bias repairs are validated.
5. **Full market inventory in RUN IT** — ensure all runners report explicit coverage reasons; no silent drops.

Owner decision required only for merges to main or any production path.