# Preregistration — N1: does official injury-report information improve NFL prop accuracy? PAPER / 0u / NON_COUNTED.

Committed after fitting on TRAINING seasons (2018-2024) and before any N1 probability is computed on the PropLine
holdout (2026 weeks 2-3, the 801 rows of prereg a1fb893c). Owner direction (#57): test genuinely new pregame
information in separate research files, rather than re-adjusting existing probabilities. P1R-B is unchanged.

## New information and its availability
- Official NFL injury report, final status (Out / Doubtful / Questionable), nflverse `injuries_YYYY.csv`.
  - Training 2018-2024: rows carry `date_modified`; only rows modified on or before game day are used
    (11 dropped).
  - Holdout 2026: the file has NO per-row timestamp. Availability is by league rule (the final report is published
    the day before the game or earlier, before every DK close in the cohort). This is rule-based, NOT timestamped,
    and is labelled so.
  - Stat corrections and later vintages may differ from what was known at the time.
- Depth charts: 2026 daily snapshots (timestamped `dt`). Used DESCRIPTIVELY only (own best pos_rank in the latest
  snapshot strictly before `closing_at`). There are no comparable timestamped training seasons before 2025, so it
  has no fitted term.
- Inactive lists: NO_DATA. There is no timestamped inactive-list source, and post-game participation is hindsight.

## N1 (fitted on 2018-2024 only; results/n1_params_fit_2018_2024.json)
- N1 projection = P1R-B projection x f, with f = max(0.2, 1 + a_Q Q + a_D D + b_V V) per stat:
  - Q, D = own status;
  - V = same-team players ruled Out/Doubtful: the sum of their last-8-game means of the stat (receiving yards for
    passing yards), divided by the team's last-8-game mean total.
- OLS without intercept of (stat - projection) on projection x {Q, D, V}, regular-season player-games with >= 3
  prior games.
- A term with fewer than 30 non-zero training rows is set to 0 (this turns off a_D for every stat: 0-5 rows).
- Priced with P1R-B's table, so P1R-B is reproduced exactly when f = 1 (the run aborts if P1R-B does not
  reproduce).

## Tests (k = 2, alpha = 0.025 each; game-clustered bootstrap, 2,000 reps, seed 20261205; identical 801 rows)
- N-A: Brier(N1) - Brier(P1R-B). PASS iff interval < 0 (the injury information improves accuracy).
- N-B: Brier(N1) - Brier(DK close). PASS iff interval < 0.

Descriptive (not tests):
- the injury-affected subset;
- the slope of (DK - P1R-B) on (N1 - P1R-B), which tests whether DK already prices the same information, using no
  outcomes;
- depth-rank groups.

Expected: few holdout rows carry injury information, so the power is low. A null N-A is "not shown", not "no effect".

## Correction C1 (after result 904b257a; owner audit #57) — restated on an EXPOSED holdout, not new evidence
1. Training injury rows now require `date_modified` strictly before kickoff (gameday + gametime, US-Eastern), not
   "on or before the game day". 12 rows dropped (11 before); the coefficients are unchanged to 4 decimals.
2. Depth rank uses offensive rows only (`pos_grp` "3WR 1TE", `pos_abb` QB/RB/WR/TE/FB). Before this, a special-teams
   rank of 1 could mark a backup as a starter. 35 rows moved from rank 1 to 2+.
N-A and N-B are unchanged. These 801 rows are exposed and are not validation.
