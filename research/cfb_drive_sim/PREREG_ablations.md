# Prereg: two input ablations for the pregame ratings. PAPER / 0u

Written before either was scored. Question: does an input group lower the margin error of the pregame map
(`pregame.TARGETS["pts"]`, which also feeds the simulator's strength number)?

- **L, line and sacks**: walk-forward opponent-adjusted sack rate, rush EPA and pass EPA (offence and defence).
- **T, signed talent**: mean grade of the last four signing classes before the season (SportsDataverse
  `cfb_recruits`), offence minus defence, alone and faded to zero over the first eight weeks.
- **Selection**: maps fitted on seasons before each of 2021-2024 and scored on that season; keep a group only
  if margin MAE falls with the 95% week-block interval below 0.
- **Confirmation**: a kept group is scored once on 2025-2026 with the map fitted on 2018-2024; it stays only if
  the interval is again below 0. These seasons were already used once for v1, so this is a second look.
- **Not used**: team talent, portal and returning-production season tables. Their roster date is not published,
  so they cannot be shown to be known before kickoff. Coaching changes: no dated table was found.
- v1 is not changed by the outcome. A confirmed group is a proposal for a v2 with its own prereg.
