# SportsEdge feature registry (Prompt 6). Started Dec 19 2026 (PAPER / 0u)

Statuses: VALIDATED · EXPERIMENTAL · REJECTED · CANDIDATE (needs a preregistration) · BLOCKED.

| Feature | Sport | Source / cost | Status | Evidence |
|---|---|---|---|---|
| Joint HCA + rating slope (HCA-J) | CBB | CBBD, free key | EXPERIMENTAL | Stage 1 pass: +0.409 MAE [0.246, 0.593], 690 games. Stage 2 forward pending (`research/cbb_hca_j/`) |
| Persistent non-primary-QB flag (QBR-17) | NFL | nflverse, free | REJECTED | +0.025 [−0.037, +0.089], 855 games (`research/nfl_qb_regime/`) |
| Dome / closed-roof scoring term | NFL | nflverse `roof`, free | REJECTED | −0.030 total MAE [−0.103, +0.039]. Team effects already absorb it (`research/nfl_dome/`) |
| Wind ≥ 10 mph, cold < 40 °F | NFL | nflverse + NWS / Open-Meteo, free | In R2 (not re-tested here) | Already in the official R2 covariates |
| Rain / snow (precipitation) | NFL | NOAA / IEM ASOS, free | BLOCKED | nflverse has no precipitation field. The historical source (IEM ASOS) is not on this environment's network allowlist. The owner chart shows rain at −8.3% team scoring and snow at +0.2% |
| Starting field position ("complementary football") | CFB | CFBD `/drives`, free key | CANDIDATE | Owner-supplied TruMedia chart (2026): points allowed per drive falls with better starting field position. To be tested as part of D9 (opponent adjustment), with a preregistration first |
| SP+ projections (Connelly, ESPN) | CFB | espn.com article | BLOCKED | `www.espn.com` is not on the allowlist. It would only ever serve as an external comparison baseline, never as a model input |
