# Individual workload replay

Run from the repo root with #835's opportunity_pool.py available.

    python -m research.nfl_player_check.replay nfl/research/data/player_compact
    python -m unittest research.nfl_player_check.test_replay

Input is the three public CSV parts pinned by SHA-256 in replay.py from [Sportsedge's compact manifest](https://github.com/bighauss/Sportsedge/blob/main/nfl/research/data/player_compact/manifest.json). The retained results.json was computed against all three verified parts. Raw files are omitted.

The benchmark allocates a team's prior mean attempts, targets and carries using uniform weights across its last eight games. The challenger decays weights by 0.8 per team game and adjusts each player's share within his position by half the difference between his last two observed snap fractions' mean and his window mean. Team budgets include a residual. These choices are exploratory. A caller with verified pregame rosters can supply a team/week-bound inactive snapshot from the three hours before kickoff. The caller must authenticate sources upstream. Availability shifts are tested on fixtures only.

## What happened

The challenger recorded lower mean absolute error for targets and carries in each of 2023, 2024, 2025 and partial 2026. In 2026 through Week 11, targets went from 1.825 to 1.811 over 1,631 graded rows and carries from 2.424 to 2.358 over 969 rows. The comparison is with a uniform allocation benchmark, not the official model. No test of market profitability or independent forward validation was performed.

## Limits

- Revised historical stats lack capture-time evidence. Actual inactives were unavailable. The replay uses the last three team games' observed players as a roster proxy and makes no inferences from current absences.
- Calendar order within a season is enforced by week. Four prior team games are required. Postseason and incomplete Week 12 of 2026 are excluded. A bye consumes no history window.
- Of 24,381 source records, 1,036 were outside that scope and 2,836 lacked workloads. Those blanks remain ungraded. The snap trend only uses records with workloads. Partial records can understate team volume. Seventeen team forecasts failed the source-total check and were held.
- Across 1,429 projected team games, 13,830 of 19,059 candidate player games had matching observed workloads. Another 1,189 observed records lacked a roster match. Only players with prior positive opportunity in the category are evaluated. Missing outcomes, debuts and healthy scratches can change the apparent accuracy advantage.
- Do not promote. Require independent pregame roster and availability evidence, complete outcomes and prospective comparison against the official model.

## Incremental contribution

The paired bootstrap resamples complete weeks 5,000 times per season. Negative changes mean lower mean absolute error. Through Week 11 of 2026, the seven eligible weeks gave a change versus recency weighting alone of +0.001 targets (95% interval −0.005 to +0.006) and −0.008 carries (−0.016 to +0.001). Neither interval excludes zero. These exploratory intervals omit multiple comparison correction. They cannot establish independent predictive value.

The joint.workload_draws function takes prior workloads, caller-verified availability for both teams and one set of traced D2 draws. It samples targets and carries, assigns completions without replacement among those targets and passes the catches to the shared ledger. Catch assignment is exchangeable and needs calibration. Inputs are illustrated in test_joint.py. The caller must supply only history available before prediction.
