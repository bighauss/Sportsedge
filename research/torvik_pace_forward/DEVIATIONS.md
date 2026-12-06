# Deviation log (prereg: "Any deviation is logged in this folder with a date")

## T1 — 2026-12-06T16:10Z, before any Dec 6 game tipped (first tip 17:00Z)
- **What:** `_pick` returned the first Torvik hit while iterating a Python *set* of ESPN name variants. Set order is randomized per process, so a name set hitting two different Torvik teams would grade non-deterministically. The DK total lookup had the same pattern.
- **Change:** such cases are now excluded with a named reason (TEAM_NAME_AMBIGUOUS / DK_TOTAL_AMBIGUOUS) and counted in the denominator; no inputs, arms, metrics, α or checkpoints change.
- **Effect on existing results:** none. Zero ambiguous names on Dec 5 or Dec 6; the Dec 5 per-row grade file re-grades **byte-for-byte** (sha256 d9effcc270b62fd5…).
- Not a model change; plumbing only. Test: `test_t1_ambiguous_team_names_are_excluded_not_order_dependent`.
