# NFL point-in-time warehouse (roadmap step 2). PAPER / 0u

`warehouse.py` captures nflverse public release tables, all on `github.com/nflverse/nflverse-data/releases`. These are the `USABLE` tables in `docs/NFL_DATA_SOURCES.md`.

**What each capture keeps:**
- the original bytes (file 0600, folder 0700, outside the repo);
- sha256, size, CSV header and row count;
- the UTC observation time.

Unchanged bytes are logged as an observation only.

**The read path:** `as_of(dir, table, t)` is the only way a historical fit may read a table. It returns the latest capture observed strictly before `t` and re-checks its hash first.

**Timing limit:** nflverse publishes no timestamps, so our observation time is the upper bound on availability. These tables are also revised after the fact. A capture taken today therefore proves nothing about what was known before an earlier game, and can only feed:
- (a) structural fits, such as shares and dispersion, that are labeled as fitted on later-revised data;
- (b) forward use from the capture time on.

**First capture**, Dec 13, 2026, 01:57–02:00Z, seasons 2019–2026:
- 99 tables captured, about 1.19 GB.
- Tables: pbp, player and team weekly stats, snap counts, depth charts, injuries, weekly rosters, PFR advanced (pass/rush/rec/def), FTN charting, officials, schedules, NGS (pass/rush/rec), contracts.
- 3 attempts returned 404: FTN charting for 2019–2021, which starts in 2022.

**No model reads these tables yet.** Each consumer will be a preregistered challenger.

    python research/nfl_warehouse/warehouse.py --seasons 2019-2026 --out DIR [--tables injuries,snap_counts]
