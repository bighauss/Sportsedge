# PGA free/public data sources: inventory (Dec 13, 2026)

Phase 1 of replacing the paid Data Golf dependency. PAPER / 0u. Nothing here changes
`models/pga/*`, frozen files or risk caps. Status vocabulary mirrors
[`docs/NFL_DATA_SOURCES.md`](NFL_DATA_SOURCES.md).

| Status | Meaning |
|---|---|
| `USABLE` | Allowed host, documented release, terms permit use. Fetched and checked Dec 13. |
| `NO_CONSUMER` | Usable, but no model reads it yet. |
| `HOST_NOT_ALLOWED` | Not reachable from this environment (proxy refused). Needs owner host approval. Not bypassed. |
| `LICENSE_HOLD` | Terms forbid scraping, sell the data, or could not be reviewed. Held until the owner rules. |
| `RULE_CONFLICT` | Using it would break a repo rule. |

**Result: no PGA source meets `USABLE` today.** The one reachable source with deep
history (ESPN) is undocumented by ESPN, so it is held, not presented as authorized.

## Provenance table

| Source | Host status (Dec 13 probe) | Terms note | History observed | Fields | Status |
|---|---|---|---|---|---|
| ESPN golf scoreboard JSON `site.api.espn.com/apis/site/v2/sports/golf/pga/scoreboard` (`?dates=YYYY` season calendar, `?dates=YYYYMMDD` event) | Reachable, HTTP 200, no key | Not documented by ESPN; the repo already classes these as "unofficial no-key ESPN JSON endpoints ... not an automatically permitted public API" (`docs/evidence/FIRECRAWL_ESPN_INJURY_CONTEXT_20261115.md`). ESPN/Disney terms pages (`www.espn.com`, `disneytermsofuse.com`) are `HOST_NOT_ALLOWED`, so terms could not be reviewed here. | See backfill below (seasons 2001-2025 observed; 1995-2000 empty). | Per player: ESPN athlete id, name, finish order, total to-par. Per round: strokes, to-par, **hole-by-hole strokes** (18 entries), **tee time** (local string with US zone, e.g. `Thu Apr 11 13:12:00 PDT 2024`). **Not present:** course name, par, yardage, CUT/WD/DQ status field. | `LICENSE_HOLD` (capture tooling built and tested, research-only, private storage) |
| ESPN leaderboard `site.web.api.espn.com/.../golf/leaderboard` | Proxy refused | n/a | n/a | n/a | `HOST_NOT_ALLOWED` |
| ESPN core API `sports.core.api.espn.com` (referenced by `$ref` links in the scoreboard; course/venue likely here) | Proxy refused | Undocumented | n/a | n/a | `HOST_NOT_ALLOWED` |
| PGA Tour stats pages `www.pgatour.com` | Proxy refused | pgatour.com terms restrict automated collection (not re-read here: host blocked). ShotLink data is licensed. | n/a | n/a | `HOST_NOT_ALLOWED` and `LICENSE_HOLD` |
| OWGR `www.owgr.com` | Proxy refused | Not reviewed (host blocked) | n/a | n/a | `HOST_NOT_ALLOWED` |
| Wikipedia tournament results `en.wikipedia.org` | Proxy refused | CC BY-SA text; MediaWiki API is documented. Would be usable for final results/cut lines if the host were allowed. | n/a | n/a | `HOST_NOT_ALLOWED` |
| GitHub open golf datasets (`api.github.com` search, Dec 13) | Reachable | Top results (`golfscrape`, `Scrape-golf-data-from-web`, `golf_scraper`, ShotLink notebooks) are scrapers of pgatour.com or ShotLink extracts, mostly with **no license**. None found that is licensed and maintained. | n/a | n/a | `LICENSE_HOLD` |
| Data Golf API (current) | n/a | Paid subscription | n/a | Skill/SG, odds | Being replaced; not used here |

`NO_DATA` for course par/yardage and player status: the reachable route does not carry them.
`player_status` is written as `UNREPORTED`; a missed cut or withdrawal is **not** inferred
from the number of rounds (see `research/pga/tee_time_pit.py`: no inferred withdrawals).
`rounds_with_strokes` is recorded so a later, sourced status can be checked against it.

## Point-in-time caveats

- Historical tee times are as ESPN shows them *now*. They are not proof of what was known
  before the round. Forward use must keep its own observed UTC capture (the tool does).
- The scoreboard has no publish timestamp; `observed_utc` is the request time.
- Local tee-time strings are converted to UTC only for known US zone abbreviations;
  anything else stays `None` with the raw string kept.

## Capture tool

`research/pga_data/capture.py` (tests: `research/pga_data/test_capture.py`, synthetic fixtures only).

- Stores original bytes as `<sha256>.json`, plus a manifest with URL, HTTP status,
  `observed_utc`, `captured_utc`, sha256, byte count. Files 0600, directory 0700.
  Refuses any directory inside the repo. `verify()` re-hashes and fails on tampering.
- Backfill: season calendar (`?dates=YYYY`) then one request per event start date
  (`?dates=YYYYMMDD`), matched by event id. Every calendar entry is kept in
  `backfill_summary.json` with status `OK`, `NO_COMPETITORS` or `ERROR:...` (full denominator).
- Normalized per-player-round rows: event, course (`NO_DATA`), round, strokes, to-par,
  holes reported, tee time raw + UTC, `player_status` (`UNREPORTED`).

## Backfill observed (Dec 13, 2026; data not committed)

Run of 1995-2026 at 0.5 s pacing, **stopped partway through 2025** (2026 not reached) to finish the commit. 1995-2000 calendars came back empty, so the observed history starts in 2001. "Parse fail-closed" = the event was missing from its date response or a competitor had no id. "No stored response" = request failed or the run stopped before it. Tee times are sparse before 2016. Counts come from re-parsing the stored private originals.

| Season | Calendar events | OK | No competitors | Parse fail-closed | No stored response | Rounds w/ strokes | w/ hole-by-hole | w/ tee time UTC |
|---|---|---|---|---|---|---|---|---|
| 1995 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| 1996 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| 1997 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| 1998 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| 1999 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| 2000 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| 2001 | 50 | 45 | 3 | 2 | 0 | 19248 | 18525 | 0 |
| 2002 | 50 | 47 | 0 | 3 | 0 | 20068 | 19482 | 0 |
| 2003 | 49 | 46 | 1 | 2 | 0 | 19727 | 18714 | 0 |
| 2004 | 50 | 46 | 3 | 1 | 0 | 19535 | 18620 | 49 |
| 2005 | 49 | 46 | 2 | 1 | 0 | 19450 | 18840 | 203 |
| 2006 | 50 | 46 | 3 | 1 | 0 | 19687 | 19455 | 159 |
| 2007 | 49 | 47 | 2 | 0 | 0 | 20231 | 20084 | 1064 |
| 2008 | 51 | 48 | 3 | 0 | 0 | 20496 | 19554 | 999 |
| 2009 | 48 | 46 | 2 | 0 | 0 | 19124 | 19044 | 1126 |
| 2010 | 51 | 49 | 2 | 0 | 0 | 19939 | 19870 | 1613 |
| 2011 | 50 | 48 | 1 | 1 | 0 | 19526 | 19449 | 1717 |
| 2012 | 50 | 47 | 2 | 1 | 0 | 19265 | 18896 | 1711 |
| 2013 | 41 | 38 | 3 | 0 | 0 | 15741 | 15692 | 104 |
| 2014 | 47 | 43 | 3 | 1 | 0 | 17046 | 16993 | 174 |
| 2015 | 49 | 45 | 3 | 1 | 0 | 17978 | 17933 | 77 |
| 2016 | 49 | 45 | 3 | 1 | 0 | 17847 | 17799 | 17847 |
| 2017 | 49 | 33 | 4 | 0 | 12 | 12731 | 12694 | 12730 |
| 2018 | 50 | 44 | 3 | 1 | 2 | 16944 | 16903 | 16920 |
| 2019 | 48 | 44 | 2 | 2 | 0 | 17428 | 17313 | 17423 |
| 2020 | 50 | 37 | 13 | 0 | 0 | 14119 | 13924 | 13938 |
| 2021 | 55 | 47 | 7 | 1 | 0 | 18124 | 17836 | 17872 |
| 2022 | 51 | 49 | 1 | 1 | 0 | 18948 | 18753 | 18804 |
| 2023 | 61 | 58 | 2 | 1 | 0 | 22417 | 22246 | 22301 |
| 2024 | 51 | 49 | 2 | 0 | 0 | 18560 | 18419 | 18449 |
| 2025 | 49 | 19 | 0 | 0 | 30 | 7254 | 7135 | 7150 |
| **Total** | 1247 | 1112 | 70 | 21 | 44 | 451433 | 444173 | 172430 |


## What the owner needs to decide

1. Whether ESPN's undocumented golf JSON may be used for research (lifts `LICENSE_HOLD`), given terms could not be read from here.
2. Host approval for `en.wikipedia.org` (documented MediaWiki API, CC BY-SA) as a second source for final results and cut/WD status, and for `www.owgr.com` once its terms are reviewed.
