# SportsEdge Completion Matrix — 2026-11-30 (updated)

**Status**: Research inventory only. All systems PAPER / 0u / NON_COUNTED. No production promotion. Frozen engine untouched.

## Priority lanes

| Lane | Status | Evidence / Open PRs | Next action |
|------|--------|---------------------|-------------|
| Settlement / Grading (P0) | IN PROGRESS | #574 (core + CFB Under fix, draft, dirty, head 27b37eef), #577, #579 | Rebase #574, independent review, ledger wiring decision |
| Independent accuracy / leakage (P1) | IMPLEMENTED (research) | #616 (NFL), #618 (CFB), #617 (CBB) — drafts, private data not committed | Public fixture replication + leakage audit |
| Prop variance / calibration | IN PROGRESS (research stacks) | #571, #573, #575, #592-#610 series | Consolidate train-only chronological fits |
| CFB props identity / market-blind | IMPLEMENTED (research) | #565 (head 5a4e4568) | End-to-end pricing path + full tests |
| CBB halves / team totals | IN PROGRESS | #533, #576, #581 | Walk-forward validation, bias investigation |
| NFL projections | PARTIAL | Existing + #474 | Margin/total accuracy, missing QB/injury/weather |
| Data PIT integrity | PARTIAL | Loaders | Historical snapshots + hashing |
| RUN IT end-to-end | PARTIAL | Multiple runners | Full market inventory, explicit NOT_CAPTURED reasons |

## Sport coverage (research readiness)

- **NFL**: Team/game present; player props research; settlement partial. Independent baseline in #616.
- **CBB**: Efficiency/tempo; halves #533; calibration #576. Underdog bias under investigation (#617).
- **CFB**: Run-it + prop challengers. Independent baseline #618.
- **MLB / NBA / NHL / PGA**: Parked / inventory only. No reactivation without owner authorization.

## Governance

- Frozen: engine/sportsedge_v5.py
- All outputs: PAPER / 0u until per-market forward evidence + owner approval
- Coordination: Issue #57

Updated by Grok autonomous session 2026-11-30 20:49 CT. Prior commit 07efe1a; this update adds rebase checklist.
