# NFL free/public data sources: inventory (Dec 13, 2026)

Coverage inventory for the owner's source list. Every source has a status; nothing is dropped. PAPER / 0u.

The repo's rules decide what counts as usable:
- authorized, documented routes only;
- no hidden endpoints;
- no scraping against a site's terms;
- DraftKings is the only price benchmark;
- no CLV;
- point-in-time inputs only.

The other limit is this cloud environment's network allowlist.

**Status key**

| Status | Meaning |
|---|---|
| `USABLE` | Allowed host and documented release. Fetched and checked on Dec 13. |
| `NO_CONSUMER` | Usable, but no model reads it yet. A model that uses it is a new challenger, preregistered first. |
| `HOST_NOT_ALLOWED` | Not reachable from this environment. Needs the owner to approve the host. |
| `LICENSE_HOLD` | The site's terms forbid scraping, or it sells the data. Held until the owner rules on licensing. |
| `RULE_CONFLICT` | Using it would break a repo rule. |

## nflverse (github.com releases: allowed, documented, no key)

All URLs are under `github.com/nflverse/nflverse-data/releases/download/`.

| Table | Path checked Dec 13 | Status | Notes |
|---|---|---|---|
| Schedules (roof, surface, rest, observed temp/wind, referee, coaches, QB starters) | `schedules/games.csv` | `USABLE`, wired | Feeds R2. The listed QB starters, rest and roof fill the slate (#693). |
| Observed game weather | in `games.csv` | `USABLE`, tested | See `research/nfl_weather_terms/README.md`: the terms show no measurable gain, so no forecast feed. |
| Weekly player stats | `stats_player/stats_player_week_2026.csv` | `USABLE`, wired | One of the two sources for the prop grader. |
| Officials | `officials/officials.csv` | `NO_CONSUMER` | Referee/crew per game. |
| Injury reports | `injuries/injuries_2026.csv` | `NO_CONSUMER` | Official report and practice status. Already holds Week 14 (4,511 rows). Has no publish timestamp, so a pre-game use must keep its own capture time. Can replace the nfl.com feed, which isn't allowed here. |
| Snap counts | `snap_counts/snap_counts_2026.csv` | `NO_CONSUMER` | Workload/timeshare. |
| Depth charts | `depth_charts/depth_charts_2026.csv` | `NO_CONSUMER` | |
| FTN charting | `ftn_charting/ftn_charting_2026.csv` | `NO_CONSUMER` | Motion, play-action, RPO, drops. |
| PFR advanced (weekly) | `pfr_advstats/advstats_week_pass_2026.csv` | `NO_CONSUMER` | Pressures, blitzes. Packaged by nflverse; we don't fetch PFR directly. |
| Next Gen Stats (weekly) | `nextgen_stats/ngs_passing.csv.gz` | `NO_CONSUMER` | The frozen N2-NGS challenger is in `research/nfl_challengers/`; no forward test has started. |
| Contracts (OverTheCap via nflverse) | `contracts/historical_contracts.parquet` | `NO_CONSUMER` | Parquet only. |
| Play-by-play | `pbp/play_by_play_2026.csv` | `NO_CONSUMER` | Red zone, third down and special teams can all be derived from it. |

## Weather

| Source | Status | Notes |
|---|---|---|
| NWS `api.weather.gov` | `USABLE` (CFB uses it) | Not wired for NFL: the backtest above found no value. |
| Open-Meteo | `USABLE`, but quota-limited | Answers 429 from this environment because the egress IP is shared. |
| Iowa Environmental Mesonet | `HOST_NOT_ALLOWED` | Only needed if observed weather in nflverse proves insufficient. |

## Everything else on the list

| Source | Status | Notes |
|---|---|---|
| Sleeper (`api.sleeper.app`, documented public API, no key) | `HOST_NOT_ALLOWED` | Strongest addition: injury and practice status as it changes. Capture value is point-in-time snapshots, which can't be rebuilt later. Needs host approval. Stored snapshots stay private (redistribution terms not established). |
| OurLads depth charts and staff pages | `LICENSE_HOLD` | Scraping only. nflverse depth charts cover depth. |
| OverTheCap site | `LICENSE_HOLD` | Use the nflverse contracts file instead. |
| NFL Officiating Observatory CSVs | `HOST_NOT_ALLOWED` | Built on nflverse officials and PBP, which are `USABLE` above. |
| Sharp Football Analysis pages | `LICENSE_HOLD` | Scraping pages; their terms not reviewed. FTN and PBP cover part of it. |
| Pro Football Reference (situational, special teams, referees, coaches) | `LICENSE_HOLD` | Sports-Reference's terms restrict bots. Use the nflverse-packaged PFR tables. |
| Action Network, Covers, Vegas Insider consensus | `LICENSE_HOLD` | Held, per the earlier owner decision. DK splits are captured in-repo. |
| SportsOddsHistory (closing lines) | `RULE_CONFLICT` | Closing lines can't feed historical fits (point-in-time rule), and CLV is out of scope. The site also redirects to covers.com, which isn't allowed. |
| nextgenstats.nfl.com JSON | `RULE_CONFLICT` | An undocumented site endpoint. Use the nflverse NGS tables. |
| NFL Big Data Bowl / neilball tracking archive | `HOST_NOT_ALLOWED`, `LICENSE_HOLD` | Competition and archive licenses; older seasons only. No live use. |
| nfldata.org | `HOST_NOT_ALLOWED` | Duplicates nflverse. |
| FantasyPros / NumberFire projections | `LICENSE_HOLD` | Scraping pages. |
| Wikipedia stadium pages | `HOST_NOT_ALLOWED` | Only needed for coordinates, and only if a weather feed is built. |
| NFL/Savant | `HOST_NOT_ALLOWED` | An interface over the same PBP. |
| ESPN public JSON | `USABLE`, wired | Grading's second source. |

## What this leaves open
- **Sleeper capture:** needs the host approved.
- **Every `NO_CONSUMER` table:** each needs a preregistered challenger before it touches a card. That starts with the injury report (nflverse) versus the QB flag, so nothing is counted twice.
