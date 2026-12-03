# DK capture redesign to fit the existing plan (DRAFT, NOT ENABLED). 2026-12-03

**Measured quota.** Run 47095655910 used the zero-credit `GET /v4/sports/` from GitHub Actions, on branch `grok-proj/odds-quota-check-20261203`:
- HTTP 200
- `x-requests-remaining: 500`
- `x-requests-used: 0`
- `x-requests-last: 0`

That is the free 500-credit/month plan. The key was never printed.
No spending is proposed. Nothing in this file is scheduled; enabling it needs owner approval in #57.

## Cost rules (The Odds API v4 docs)
- `/v4/sports` and `/v4/sports/{sport}/events` cost **0**.
- `/v4/sports/{sport}/events/{id}/odds` costs **markets × regions** per call. `bookmakers=draftkings` counts as 1 region.
- `/v4/sports/{sport}/odds` (featured markets, all events at once) costs **markets × regions** per call, regardless of how many events it returns.

## Budget (credits per 30 days)
| line | design | credits / month |
|---|---|---|
| NFL props (primary) | One event-odds call per game about 15 min before kickoff, with `bookmakers=draftkings`. Markets: player_pass_yds, player_rush_yds, player_reception_yds, player_receptions = 4 credits. About 16 games/wk × 4.3 wk | ≈ 275 |
| CBB spreads+totals (secondary) | One `/odds` call per day at 10:00 CT and one at 17:00 CT, markets=spreads,totals, `bookmakers=draftkings`. That is 2 × 2 = 4/day × 31 | ≈ 124 |
| reserve | Hard floor; covers the existing manual NFL pilot (≤ 93 per 31 days) | ≥ 94 |
| **total** | | **≤ 500** |

MLB is out of season, so it gets nothing. CFB bowl/playoff weeks could swap in for the CBB line, at 4 credits per call.

## Guards (all required before enabling)
1. Before every paid call, make a free `/v4/sports` call and read `x-requests-remaining`. **Abort** if remaining − cost < reserve (94), or if the month-to-date spend from the ledger exceeds the plan line.
2. Discover events through the free `/events` endpoint. Then pay only for events that have a commence time in the [T−20 min, T−5 min] window. Skip a game if it has already started, which keeps timestamps strictly pregame.
3. Store raw responses only in the encrypted archive (SPORTSEDGE_ARCHIVE_FERNET_KEY). Commit only aggregates. Label everything `sportsbook=draftkings`, never consensus.
4. Log `x-requests-last` for each call, and fail the job if it is greater than the planned cost.
5. Trigger with `workflow_dispatch` only, until the owner approves a schedule. The draft workflow is `research/proj_capture/dk_capture_500.yml.txt`. It is deliberately **not** under `.github/workflows/`.

## Why this beats the earlier design
The earlier `DK_PROP_CAPTURE_DESIGN.md` assumed a paid tier. This plan keeps the one NFL snapshot per game that WD1 actually needs: a verified pregame DK close, so we can grade P(over). It does so within the free plan.
