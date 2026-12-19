# Deviation log (prereg: "Any deviation is logged in this folder with a date")

## T1 — 2026-12-06T16:10Z, before any Dec 6 game tipped (first tip 17:00Z)
- **What:** `_pick` returned the first Torvik hit while iterating a Python *set* of ESPN name variants. Set order is randomized per process, so a name set hitting two different Torvik teams would grade non-deterministically. The DK total lookup had the same pattern.
- **Change:** such cases are now excluded with a named reason (TEAM_NAME_AMBIGUOUS / DK_TOTAL_AMBIGUOUS) and counted in the denominator; no inputs, arms, metrics, α or checkpoints change.
- **Effect on existing results:** none. Zero ambiguous names on Dec 5 or Dec 6; the Dec 5 per-row grade file re-grades **byte-for-byte** (sha256 d9effcc270b62fd5…).
- Not a model change; plumbing only. Test: `test_t1_ambiguous_team_names_are_excluded_not_order_dependent`.

## R1 — 2026-12-19T12:00Z, before any Dec 19 game tipped (first tip 17:00Z); owner go "Do what you recommend"
On neutral-site games ESPN sometimes swaps home/away labels between the pregame slate and the finals (Dec 5 event 401929280; Dec 12 event 401920897). The DK capture keeps the pregame orientation, so `forward.py grade` matched no final and the game fell out; the drop does not depend on the result. From the 2026-12-19 slate on, the finals file given to `forward.py grade` is first passed through `research/cbb_daily/frozen_inputs.py reorient-finals` (branch claude/gracious-dirac-5rd52u), which restores the pregame labels only on events that are neutral-site in both files with the same two teams (only `homeAway` moves; scores stay with their teams). `forward.py`, k, arms, inputs and the decision rule are unchanged. Dates already graded (Dec 5, 6, 12) keep their original grades; an uncounted check of Dec 12 recovers the one dropped game (75 -> 76).
