# Dec 19 2026 owner ruling: proportional no-vig is official (D13)

**Ruling, from the owner's message this session:** "Proportional remains the official no-vig method." "Record moneyline sensitivity to no-vig assumptions as uncertainty, not an automatic rejection threshold." "Alternative no-vig methods: REJECTED for production adoption based on current evidence." Evidence: DV-2 found 0 of 15 challengers supported after Holm (`research/devig_shin/`).

## What this changes
- It **supersedes, for non-frozen code paths,** the earlier documentation lines in `docs/MIGRATION.md` and `docs/history/PROJECT_HISTORY.md`: "POWER_V1 is authoritative … a spread over 1.0pp blocks the market". Those files are historical records and are left as they are.

## What stays frozen
- `engine/sportsedge_v5.py` (sha256 `72ccaad7…`), `engine/sportsedge_v2.py` and `research/r5/nfl/sportsedge_v5.py` keep `devig_power` (POWER_V1). Their historical outputs remain POWER_V1 results and are not recomputed.
- Frozen challenger `research/nfl_challengers/lane_a/lane_a_card_gates.py` keeps its `DEVIG_SENSITIVITY_BLOCKED` gate (a +400 side with a >1.0 pp spread). Removing it would mean editing a frozen challenger, so it needs an explicit owner go.

## Standardization status, verified Dec 19
- All 11 non-frozen two-way implementations in runners, models, ledgers and harnesses are already proportional.
- `research/audit/test_devig_consistency.py` now locks that in. It also asserts that frozen v5 still differs (POWER_V1) on longshots, so the split stays visible.
- No runner code needed to change.

## Labeling issue, flagged and not changed
Two Dec 12 research copies (`research/cbb_lane_engine/runit_cbb_20261212_{recapture,repaired}/price_*.py`) describe their proportional devig as "POWER_V1-style". That label is wrong; the math is proportional. They are historical run artifacts and are left as they are.

## Uncertainty reporting
- `research/audit/pregame_edge_audit.py` already flags `LONGSHOT_METHOD_SENSITIVITY_REQUIRED` above +400. That is a flag, not a block, which matches this ruling.
- DV-2 measured the size of the uncertainty: 1.1–1.7 pp mean on moneylines and under 0.07 pp on spreads and totals.
