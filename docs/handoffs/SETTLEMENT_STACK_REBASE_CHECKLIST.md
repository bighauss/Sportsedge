# Settlement Stack Rebase Checklist — 2026-11-30

**PRs**: #574 (core, head 27b37eef53c8903079423adea0cb3cf20004888a, dirty), #577 (stacked), #579.

## Required before ready-for-review
1. Rebase `claude/settlement-core` onto current main.
2. Resolve any conflicts without altering frozen GradeRecord semantics or DNP=VOID rule.
3. Confirm CI green on exact new head (settlement-core.yml + existing suites).
4. Wire shared settle() into CBB/NFL ledgers only after independent review (or keep research-only adapter).
5. Independent reviewer confirms: no team-total prop grading, period sums enforced, two-way ML only, no invented results.

All PAPER / 0u / NON_COUNTED. Owner approval required for any production path.
