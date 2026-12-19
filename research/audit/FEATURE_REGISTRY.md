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
| CFB opponent adjustment OA-1 (ridge off/def/HFA on points) | CFB | CFBD `/games`, free key | **EXPERIMENTAL (screen PASS)** | 807 games, 2025 season, walk-forward. MAE 14.545 → 13.594, gain +0.951, CI [+0.262, +1.596]. Closing line 11.800. See `research/cfb_opp_adj/` |
| CFB benchmarks: SP+, FPI, SRS, Elo | CFB | CFBD `/ratings/*`, free key | AVAILABLE (comparison only) | Boise @ Texas: the model has Texas by 5.0. Benchmark team gaps: SP+ 8.3, SRS 10.6, FPI 15.4. Never a model input |
| CFB benchmarks: FEI, Sagarin, Massey | CFB | external sites | BLOCKED | Not allowlisted, so free access is unverified |
| NFL independent player props U1 (usage × rates) | NFL | nflverse warehouse | IN FORWARD TEST | Holdout: beats a trailing-8 proxy line, but this is not a DK test. The DK forward test is preregistered (k=1 log loss vs DK no-vig, ≥300 rows / ≥20 games). Dec 19: 39 rows enrolled. Known gap: D12 (stale shares) |
| No-vig methods DV-1/DV-2 (proportional, additive = Shin, power = logarithmic, odds-ratio) | NFL/CFB/CBB | nflverse schedules, CFBD/CBBD DK lines | **REJECTED for now (0/15 after Holm)** | DV-1 CFB "Shin PASS" did not replicate on the 2026 holdout. MLs tilt toward favorites but not significantly; spreads/totals show no difference. On MLs the method moves market probability 1.1–1.7 pp. Retest only as one new prereg on CBB ML at season end. `research/devig_shin/` |
| Source list from owner paste (Dec 19): SportsDataverse/cfbfastR/hoopR, nflverse, CFBD/CBBD, pybaseball, Retrosheet/Lahman, WalrusQuant, elote, nflseedR | all | GitHub / package registries | MOSTLY IN USE | nflverse, CFBD, CBBD, Retrosheet and WalrusQuant (bayesRatings, NFL history) are already used. `sportsleader-data` covers MLB/NBA/NFL/NHL only, **not CFB/CBB** as the paste said. MCP server evaluated Dec 19 under conditional approval: **NOT ADOPTED** (duplicative ESPN wrapper; odds via ESPN core, Kalshi or Polymarket; 1 critical + 3 high npm advisories), see `research/audit/WQ_MCP_EVAL_20261219.md`. SBR odds archive: licensing unverified. ESPN undocumented feeds: no expansion beyond current use. X threads unverifiable (x.com not allowlisted) |
| SP+ projections (Connelly, ESPN) | CFB | espn.com article | BLOCKED | `www.espn.com` is not on the allowlist. It would only ever serve as an external comparison baseline, never as a model input |
