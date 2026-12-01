# SportsEdge Completion Matrix — 2026-11-30

**Status**: Research inventory only. All systems PAPER / 0u / NON_COUNTED. No production promotion. Frozen engine untouched.

## Priority lanes

| Lane | Status | Evidence / Open PRs | Next action |
|------|--------|---------------------|-------------|
| Settlement / Grading (P0) | IN PROGRESS | #574 (core + CFB Under fix, draft, dirty), #577, #579 | Rebase #574 onto current main, wire to ledgers, independent review |
| Independent accuracy / leakage (P1) | IMPLEMENTED (research) | #616 (NFL), #618 (CFB), #617 (CBB) — drafts, private data not committed | Independent replication on public data, leakage audit |
| Prop variance / calibration | IN PROGRESS (research stacks) | #571, #573, #575, #592-#610 series | Consolidate train-only fits, chronological validation |
| CFB props identity / market-blind | IMPLEMENTED (research) | #565 (head 5a4e4568) | Full end-to-end + pricing path |
| CBB halves / team totals | IN PROGRESS | #533, #576, #581 | Walk-forward, bias fixes |
| NFL projections | PARTIAL | Existing models + #474 | Margin/total accuracy, QB/injury/weather inputs |
| Data PIT integrity | PARTIAL | Various loaders | Historical snapshots, hashing |
| RUN IT end-to-end | PARTIAL | Multiple runners | Full market inventory, no silent drops |

## Sport coverage (research readiness)

- **NFL**: Team/game projections present; player props research; settlement partial. Needs independent validation.
- **CBB**: Efficiency/tempo models; halves research (#533); calibration (#576). Underdog bias under investigation.
- **CFB**: Run-it + prop challengers. Independent baseline #618.
- **MLB / NBA / NHL / PGA**: Parked / research inventory. No production reactivation without authorization.

## Governance

- Frozen: `engine/sportsedge_v5.py`
- All outputs: PAPER / 0u until per-market forward evidence + owner approval
- Coordination: Issue #57

Updated by Grok autonomous session 2026-11-30. Exact SHAs from PR reads: #574 head 27b37eef53c8903079423adea0cb3cf20004888a.
