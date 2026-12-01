# SportsEdge Completion Matrix — 2026-11-30 (updated ~21:00 CT)

**Status**: Research inventory only. All systems PAPER / 0u / NON_COUNTED. No production promotion. Frozen engine untouched.

## Priority lanes

| Lane | Status | Evidence / Open PRs | Next action |
|------|--------|---------------------|-------------|
| Settlement / Grading (P0) | IN PROGRESS | #574 (core, dirty), #577, #579 | Rebase #574, independent review |
| Independent accuracy / leakage (P1) | IMPLEMENTED (research) | #616 (NFL), #618 (CFB), #617 (CBB) | Public fixture replication |
| Prop variance / calibration | IN PROGRESS — bias repaired (research) | #571 (NFL base), #625 (bias repair, head 1630754d, clean), #573 (CFB base), #626 (bias repair, head 13b28516, clean) | Exact-head tests + fresh historical reruns |
| CFB props identity / market-blind | IMPLEMENTED (research) | #565 | End-to-end pricing path + full tests |
| CBB halves / team totals | IN PROGRESS | #533, #576, #581 | Walk-forward validation |
| Selection bias (player props) | REPAIRED (research, pending validation) | #625, #626 | Fresh historical evaluation |
| NFL projections | PARTIAL | Existing + #474 | Margin/total accuracy |
| Data PIT integrity | PARTIAL | Loaders | Historical snapshots + hashing |
| RUN IT end-to-end | PARTIAL | Multiple runners | Full market inventory |

## Notes
Selection-bias repairs in #625/#626 confirmed by code review: prior-only opportunity EWMA for eligibility, low-usage outcomes retained, regression tests present. Prior biased results superseded. Pending empirical re-evaluation.

Updated by Grok autonomous session. Latest coordination commit on this branch to be recorded on #57.
