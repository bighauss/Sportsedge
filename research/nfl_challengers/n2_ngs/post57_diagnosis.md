## N2 low-receiving-line diagnosis — CONFIRMED, mechanism found (Rocky, owner order Dec 6)

Plain English: the defect is real, and it is not in N2's adjustments — it is in the shared pricing table that both N2 and P1R-B use. That table prices receiving yards from a pooled distribution where low-usage players record zero yards about half the time, so low yards lines come out at 3–6% to go over. The same table's receptions numbers for the same player say zero catches is far less likely — and when a player catches 2+ passes he clears these low yards lines over 92% of the time. The yards numbers on low lines are wrong; the receptions numbers are the believable side.

Evidence:
- Enrolled rows (commit cbe7ba9c): Hampton P(2+ rec) = 0.461 vs P(over 9.5 yds) = 0.044; Croskey-Merritt 0.242 vs P(over 6.5) = 0.047. P1R-B's own p_b matches p_n2 on every flagged row — N2's injury/depth multipliers are ruled out; the fault is upstream in the frozen empirical-ratio pricer (PR #670, head 02a9d4715a): each stat is priced from its own univariate ratio distribution, yards are never conditioned on receptions, and the low-forecast yards bins are zero-inflated by pooled low-usage player-games.
- Ground truth (nflverse 2023–2026, 10,021 player-games with 2+ receptions): P(yards > 9.5 | 2+ rec) = 0.925, P(> 6.5) = 0.961. Hampton's floor is ≈ 0.43, not 0.044.
- Across today's 200 enrolled rows: of 28 testable receptions/yards pairs, 5 are flagged inconsistent (3 at lines < 10, 2 at 10–20, 0 at 20+). All 8 receiving-yards rows priced under 10% sit at lines ≤ 13.5; no yards row at 20+ and no receptions row prices that low.
- Full write-up: DIAGNOSIS.md in Rocky's build dir (~/workspace/ngs_challenger_20261206/), with the analysis script and row-level numbers beside it.

DONE: diagnosis complete; mechanism identified in the shared pricer, with row-level evidence.
STATE: N2 frozen and untouched; enrolled rows grade as they are. Validated edges 0. PAPER / 0u.
NEXT: Part 2 (NGS pull + N2-NGS challenger, build + preregistered backtest only) proceeds; its prereg reports the low-line (<20) receiving-yards subset separately because the challenger inherits this fault through the same pricer.
BLOCKED: none for the diagnosis. Any fix to the pricer is a new construction needing its own owner go — not started.
