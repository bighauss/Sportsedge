# Data sources: inventory, point-in-time archivers, licence basis (2026-12-26, PAPER / 0u)

> **Owner rulings 2026-12-26 (supersede the readings below):** Torvik and Haslametrics are **manual only**: the archiver refuses to fetch them (`MANUAL_ONLY_OWNER_RULING`); owner-downloaded files go through `reparse` / `--import-torvik`. The one Torvik/Haslametrics snapshot already taken is kept as history. Open-Meteo and NWS stay in use under their own API terms: stay inside Open-Meteo's free non-commercial limits with the CC BY 4.0 attribution "Weather data by Open-Meteo.com", and send an honest identifying User-Agent to NWS; re-rule if SportsEdge is ever monetized.

Local branch `local/data-sources-20261226` (base `14fb83e0`). Not pushed. Nothing is scheduled, and no model weight,
card, frozen file or historical record changed. Nothing here is a validated edge or an authenticated sportsbook price.

**Outcome asked for:** a list of every source the repo reads, plus daily snapshot archivers that keep point-in-time
history, run once. **Pass/fail check:** each archiver either captures its source (original bytes, sha256, capture UTC,
normalized CSV) or fails closed with a named state. Both outcomes occurred in the run below.

## 1. Inventory: what the repo already reads

The list comes from grepping hosts in `models/ research/ sportsedge/ tools/ nfl/ engine/ integrations/ ledger/`
(excluding tests and example hosts). **PIT archive** means the code saves the original bytes with sha256 and a UTC
capture time. **Official** means the sport's official runner reads the source today.

| Source (host) | Sport | Provides | Licence / terms basis | Code | PIT archive? | Official? | Gap |
|---|---|---|---|---|---|---|---|
| CollegeBasketballData (`api.collegebasketballdata.com`) | CBB | Adjusted ratings, games, boxes, players | Free key, provider terms | `daily_ratings_capture.py`, `cbbd_prospective_capture.py`, `cbb_run_it.py` | Yes | **Yes**, the CBB runner | None in this lane. Not called here (zero-CBBD rule) |
| CollegeFootballData (`api.collegefootballdata.com`) | CFB | SP+, PPA, games, lines | Free key, provider terms | `daily_ratings_capture.py`, `cfb_run_it.py` | SP+ yes | **Yes**, the CFB runner (card model weight 0) | Not called here |
| nflverse (GitHub release assets) | NFL | games.csv (closing lines, rest, roof, temp, wind), pbp, rosters, snaps, FTN charting | CC-BY 4.0. Some sets are share-alike; FTN charting has its own carve-out, so attribute and do not relicense | `forward_public_nfl_archive.py`, `runit_nfl.py`, `nflverse_second_source.py`, `models/nfl_dfs/*` | Yes, forward archive | **Yes**, the NFL R2 runner (`--history`, upcoming-row fill) | games.csv `temp`/`wind` are game-time values, not pregame forecasts (see §4) |
| Open-Meteo (`api.open-meteo.com`) | NFL/CFB/MLB/PGA | Hourly forecast | CC BY 4.0, **non-commercial free tier**, attribution "Weather data by Open-Meteo.com" | `sportsedge/data/open_meteo_pit.py`, `cfb_run_it.py` | Yes (`open_meteo_pit`) | **Yes**, NFL R2 wind/temp (owner go 2026-12-26) and CFB | robots.txt is `Disallow: /` (see §3). Shared egress IP hits the daily quota |
| NWS (`api.weather.gov`) | NFL/CFB/MLB | Gridpoint and hourly forecast | US Government work, public domain | `cfb_run_it.py` NWS fallback; **new** `nws` archiver | **New** archiver (blocked by robots) | CFB fallback only | robots.txt is `Disallow: /` |
| Bart Torvik (`barttorvik.com`) | CBB | Team results CSV (adjOE/DE/tempo/barthag), player stats | **No stated terms: private research only**, no redistribution | `sportsedge_cbb_model.py` (legacy v5 inputs), `daily_ratings_capture.py --import-torvik`, `torvik_point_in_time_baseline.py`, `cbb_peer_card.py` | Manual import only, until now. **New** archiver (captured) | Not by the current CBB runner (CBBD); the frozen v5 model reads Torvik-shaped CSVs | Daily history was missing; the new archiver fills it |
| Haslametrics (`haslametrics.com`) | CBB | ratings.xml (adjOE/DE, pace) | **All rights reserved: private research only** | `research/crosscheck/pull_haslametrics.py`, `hasla_torvik_divergence.py`, `cbb_peer_card.py` | Partial: raw XML + sha + UTC, but written into `research/lane_intakes/` (gitignored) | No. Cross-check only | **New** archiver keeps it outside the repo, mode 0600 |
| nfelo (`www.nfeloapp.com`) | NFL | Power ratings (nfelo, QB adj, value) | Public page; no reuse licence found, so private only. The model code is open source | `research/crosscheck/pull_nfelo.py` | Partial: CSV + sha, **no raw HTML** | No | **New** archiver keeps the raw HTML |
| DRatings (`www.dratings.com`) | NFL/CFB/CBB | Per-game win %, predicted points (pages also show book prices) | Public page; no reuse licence found, so private only | `research/crosscheck/pull_dratings.py` | Partial: CSV + sha, no raw HTML | No | **New** archiver. The book prices it shows are **not** extracted and are not DK originals |
| Baseball Savant (`baseballsavant.mlb.com`) | MLB | Statcast search CSV; expected-stats leaderboards | MLBAM terms: personal, non-commercial; no redistribution | `research/crosscheck/pull_baseballsavant.py` (structure test) | Structure test only | No. The MLB model is in maintenance | **New** season-end leaderboard archive (captured once) |
| MLB Stats API (`statsapi.mlb.com`) | MLB | Finals for grading | MLBAM terms | `sportsedge/validation/mlb_statsapi_grader.py` | Grader | Grading only | Off season |
| Retrosheet (`www.retrosheet.org`) | MLB | Historical event files | Free with the required Retrosheet notice | No fetcher in code; local samples per the inventory doc | n/a (historical) | Not live | robots disallows `/gamelogs/` and `/boxesetc/`; use the downloadable event files only |
| Sleeper (`api.sleeper.app`) | NFL | State, injury status | Documented public read-only API | `research/nfl_injury_sleeper/sleeper_state.py`, `sleeper.py` | Yes | No (research) | Not run in this lane |
| BestBook (`bestbook.app`) | multi | Public homepage example prices | Public page; an aggregator, not a book original | `sportsedge/odds/bestbook_public_reference.py` | Yes | No | Not DK-authenticated |
| ESPN (`site.api.espn.com`) | CBB/NFL | Scoreboard, finals, venue | **Owner: no automated pulls** (confirmed Dec 25 2026; same as `COMPLETION_REPORT_20261226.md` section 8). No documented API or data licence | `cbb_run_it.py`, `cbb-grade.yml`, `cfb-grade.yml`, `qb_check.py`, `espn_final_evidence.py`, `cbb_pace_p1/forward_grade.py`, `free_models.py`, `pga_data/capture.py`, `firecrawl_espn_*` | Some | CBB runner live path | Not touched in this lane |
| The Odds API, Data Golf, API-Sports, Firecrawl | odds / PGA / misc | Paid or keyed | Paid: **not used** ($0 rule) | `live_odds_capture.py`, `datagolf_capture.py`, others | Receipts exist | No | PGA has no free strokes-gained history (HOLD) |
| Hoop-Explorer, Warren Nolan, MoneyPuck, cdn.nba.com | CBB / NHL / NBA | Exports, legacy audit, other sports | Varies | `hoop_explorer_research.py` (manual export), `loaders.py`, legacy audit | Manual or none | No | Out of the five-sport scope or manual only |
| pbpstats, rustybills, redzoneiq | — | Reachable but unused | pbpstats is NBA/WNBA only. rustybills robots disallows `/predictions`, `/props`, `/history` | none | — | — | Not adopted |

## 2. New archiver: `sportsedge/data/public_snapshot_archiver.py`

**Rules it enforces:**
- **Robots first:** each run reads `robots.txt` for the `sportsedge-research` agent and honours Crawl-delay (Torvik: 10 s).
- **One page:** one no-redirect GET per page. A redirect, a cross-host URL, a non-200 or an empty body fails closed.
- **Private storage:** original bytes, robots bytes and the receipt go to `--out/<source>/<UTC stamp>/`. The directory is
  mode 0700 and the files are create-only, mode 0600. A path inside the repository is refused.
- **Strict parsing:** the parser builds `normalized.csv` and fails closed on a missing or renamed column, row width,
  duplicate identity, out-of-range value or census drift.
- **Reparse without refetching:** `reparse --write` re-parses the saved bytes after a hash check. It adds a separate
  `normalized.reparse.csv` and `reparse.json`; the original receipt is never modified, and the observation time stays
  that of the original capture.
- **Receipt fields:** `provider_published_utc` is always `null` (no publisher-time claim), `consumed_by_official_model`
  is `false`, and `official_counted` and `approved_stake_u` are 0.
- **Not scheduled:** a dry run is the default, and the archiver refuses to run under GitHub Actions. The owner decides
  any schedule.

```
python -m sportsedge.data.public_snapshot_archiver list
python -m sportsedge.data.public_snapshot_archiver archive all --out PRIVATE_DIR --execute
python -m sportsedge.data.public_snapshot_archiver archive nws --venue GB_lambeau,44.5013,-88.0622 --out PRIVATE_DIR --execute
python -m sportsedge.data.public_snapshot_archiver reparse PRIVATE_DIR/<source>/<stamp> [--write]
```

Sources: `torvik_team_results`, `haslametrics_ratings`, `nfelo_power_ratings`, `dratings_{nfl,cfb,cbb}`,
`savant_expected_{batter,pitcher}`, and `nws` (two pages: `points`, then the `forecastHourly` URL; the second must be
on the same host). Open-Meteo already has its own archiver (`open_meteo_pit.py`) and is not duplicated here.

Overlap, flagged but not changed: the bundled `research/crosscheck/pull_*.py` scripts came in unchanged from the
Dec 12 handover, with manifest hashes. They use a browser-like User-Agent, do not check robots.txt and do not keep raw
HTML. The new archiver supersedes them for point-in-time use. They have not been edited or deleted.

## 3. Run once, 2026-12-26 ~01:31 UTC

Snapshots are stored privately outside the repo. No third-party data is committed.

robots.txt checks (UA `sportsedge-research`; sha256 prefix in brackets):

| Host | robots result |
|---|---|
| barttorvik.com [4a2cbfcf] | `*` allows `/<season>_team_results.csv`, with Crawl-delay 10 (honoured). It disallows `/*.json`, the time-machine pages and others. It names **ClaudeBot and anthropic-ai** with `Disallow: /`. Our agent string falls under `*`. **Owner should confirm** this reading; if not accepted, go back to `--import-torvik` manual import. |
| haslametrics.com [e3b0c442] | Empty file, so everything is allowed |
| www.nfeloapp.com [df1207f9] | `/nfl-power-ratings/` allowed. `/api/` and `/_next/data/` disallowed |
| www.dratings.com [73348eb8] | All allowed |
| baseballsavant.mlb.com [3f4b3675] | All allowed |
| api.weather.gov [331ea909] | **`Disallow: /`**, so the archiver failed closed: `BLOCKED_ROBOTS_DISALLOWED` and no forecast GET |
| api.open-meteo.com [efdb5938] | **`Disallow: /`**. Not run. The existing `open_meteo_pit.py`, the CFB NWS fallback and the NFL R2 weather feed do not check robots. Both hosts are documented APIs that invite programmatic clients, so this is an **owner decision**, not a code fix in this lane |
| www.retrosheet.org [d43bd560] | Disallows `/gamelogs/` and `/boxesetc/` |
| nfl.rustybillsports.com [f7e60d42] | Disallows `/predictions`, `/props`, `/history` and others |
| api.pbpstats.com | 404 (no robots file) |

Captures (full sha256 values are in the private receipts):

| Source | State | Raw bytes | Raw sha256 | Rows | Normalized sha256 |
|---|---|---|---|---|---|
| torvik_team_results (2027 season) | CAPTURED | 212,238 | `5cb801b4666299ac…19b1` | 365 | `7bc8c14c8401b4c4…4085` |
| haslametrics_ratings | CAPTURED | 1,229,686 | `77d85e2238194543…4c55` | 365 | `413162a848dd9483…a1ee` |
| nfelo_power_ratings | BLOCKED_SCHEMA_NFELO_TABLE_NOT_UNIQUE (first parser) → **reparse** of the same bytes | 955,648 | `c5c30a28162948c0…f9c1` | 32 | `25987b2b70c23963…c84a` (reparse) |
| dratings_nfl | CAPTURED | 76,496 | `8a8d41fb5f7adc48…ac51` | 2 | `7d63e73bd46c88f7…65d6` |
| dratings_cfb | CAPTURED | 49,845 | `f65c4ed54a53e17e…1219` | 5 | `ef5bb8b54db25bf4…34ec` |
| dratings_cbb | CAPTURED | 59,191 | `cf4dc3e91979d3c0…4832` | 11 | `834826f51b537033…36bb` |
| savant_expected_batter (2026, qualified) | CAPTURED | 35,059 | `c23e05804dd76919…079e` | 246 | `133803de77c824a0…7024` |
| savant_expected_pitcher (2026, qualified) | CAPTURED | 55,761 | `3d58be7162409357…9720` | 339 | `7d239e0c1254a0fc…ba46` |
| nws_GB_lambeau | BLOCKED_ROBOTS_DISALLOWED | 0 | — | 0 | — |

Notes on the run:
- **nfelo:** the first parser was written before the page had been seen, so it failed closed. The final parser
  reproduces the other seven captured CSVs byte-for-byte (same normalized sha256).
- **DRatings:** each page lists only one day's upcoming slate (NFL 2 games on 12/26, CBB 11, CFB 5 bowls). Times are
  kept exactly as published and are probably UTC; they must not be read as local tip times.
- **Torvik:** the earlier code comment says Torvik returns 403 to data-centre IPs, but today it answered 200 from this
  environment.

## 4. Trends: what supports point-in-time testing

**Existing trends work.** `research/trends/` lives on branch `claude/capture-integrity-check` (commits `39520974` and
`9a4a6c71`, not on this base). It preregistered 8 classic NFL trends (k = 8) on nflverse `games.csv` (pinned sha256
`8735bb11…`) against `spread_line` and `total_line`, labelled `NFLVERSE_CLOSING_LINE_NOT_DRAFTKINGS`. The result was
0/8 advanced, and all 8 are retired.

**Already-archived sources that support trends today:**
- **nflverse `games.csv`** (`forward_public_nfl_archive.py`): closing lines, rest, division, roof. These fields are
  known pregame except the closing line, which is known only at kickoff. A trend measured against the close can be
  tested this way, but it cannot be bet at decision time.
- **CBBD adjusted ratings / CFBD SP+ daily captures** (`daily_ratings_capture.py`): as-of-date ratings for "team in a
  similar spot" conditioning in CBB and CFB.
- **Sleeper state captures:** NFL week and season state only.

**New snapshots that would make future trend tests point-in-time** (each needs daily runs going forward; there is no
backfill):
- **Torvik and Haslametrics, daily:** as-of ratings for CBB situational trends (rating gap, tempo mismatch) without the
  season-end leakage that current-page pulls carry.
- **nfelo, daily:** as-of NFL rating, QB adjustment and record, for "records in similar spots" without hindsight.
- **DRatings, daily:** a published pregame win % and score to compare against DK's price at the same time.
- **Pregame weather (NWS / Open-Meteo per venue):** nflverse `temp`/`wind` are game-time values, which is hindsight
  for a pregame weather trend. Only forecasts archived before kickoff are clean. The live run is blocked until the
  owner rules on the robots question in §3.
- **Savant season-end 2026:** MLB priors for spring 2027 tests. Take one capture now (done); in-season it would need
  daily captures.
- **Still required for any DK claim:** time-stamped DraftKings prices from the owner's own screenshots. No archiver here
  replaces that.

## 5. Collected versus consumed

| Status | Sources |
|---|---|
| Consumed by an official runner | CBBD (CBB), CFBD (CFB), nflverse and Open-Meteo (NFL R2), Open-Meteo/NWS (CFB) |
| Collected, consumed by nothing official | Torvik daily (CBB runner uses CBBD), Haslametrics, nfelo, DRatings, Savant, Sleeper, BestBook |

Wiring any of the collected-only sources into a model would need its own preregistered test and owner approval. It
is out of scope here.

## 6. Verification

`change -> verification -> expected result`:
- **Archiver code** → `pytest sportsedge/data/test_public_snapshot_archiver.py` (synthetic fixtures only) → 16 pass.
- **Live run** → one capture per source → each source CAPTURED or fails closed with a named state, as in §3.
- **Repository suites** → per-directory pytest on `research`, `models`, `tools` and `sportsedge` → see the commit
  message and the lane report.

## 7. Owner-delivered Torvik / Haslametrics daily snapshots (wired 2026-12-26, cross-check only)

The owner's own job, which runs outside this repository and outside GitHub, pulls Torvik `team_results.csv` at
06:21 CT and Haslametrics `ratings.xml` at 06:26 CT. No SportsEdge code fetches either site; the archiver stays
`MANUAL_ONLY`. The importer is `models/cbb/cbb_ratings_snapshots.py`.

**Handover.** Put each day's folders in a private location, such as a private Drive folder that is not shared
beyond the owner, then copy them to a local private directory outside the repository. Never commit them. Each pull
is one folder holding the original file and a `manifest.json`:

```json
{"source": "torvik_team_results", "vintage_date": "2026-12-27", "capture_utc": "2026-12-27T12:21:04Z",
 "state": "CAPTURED", "late_pull": false, "raw_file": "2027_team_results.csv", "raw_sha256": "sha256:<64 hex>"}
```

Use `"source": "haslametrics_ratings"` for the Haslametrics file. A refusal is a manifest with any other `state`
(for example `"BLOCKED_HTTP_403"`) and no raw file. `vintage_date` is the Central-time date of `capture_utc`. A
late pull is shown by `late_pull: true` or by `"late-pull"` in `labels`. The importer also counts any capture after
10:00 CT as late, even when it has no label. **Assumption:** these field names were not taken from the other
agent's manifests, which were not available here. If the delivered manifests use other names, map them once or
send one sample, and the reader will be adjusted. Until then, a manifest with other names reads as refused, never
as usable.

**Rules applied.**
- The raw file's sha256 must match the manifest, or the pull is `REFUSED_RAW_SHA256_MISMATCH`.
- The raw file is parsed again with the archiver's `parse_torvik` / `parse_haslametrics`. The delivered parsed
  CSV is not read.
- A game uses its own CT date's vintage only if the capture is not a late pull and `capture_utc` is before tip.
- When the same-day vintage is missing, refused, late or after tip, the game may use the **prior** CT date's
  vintage, including a late pull from that date, labelled `USED_PRIOR_DAY_VINTAGE` with a note naming the reason.
  Nothing older is used; without a prior-day vintage the game gets `NO_DATA`.
- When one date has duplicate pulls, the earliest pregame capture is kept. Every copy is flagged
  `DUPLICATE_VINTAGE_n`, and the later captures are marked `SUPERSEDED_DUPLICATE_LATER_CAPTURE`.
- Refusals and failed checks stay in the table, so the full set of attempted pulls is kept.

```
python models/cbb/cbb_ratings_snapshots.py import DELIVERED_DIR --out PRIVATE_DIR      # point-in-time table
python models/cbb/cbb_run_it.py ... --ratings-snapshots DELIVERED_DIR                  # runner cross-check
```

**Consumed versus cross-check.** No official CBB number uses these snapshots. With `--ratings-snapshots`, the
runner adds `ratings_crosscheck.json` and a section at the end of `cbb_card.md`. For each game the section shows
the Torvik and Haslametrics margin and total (additive efficiency, HCA 2.0819 except at neutral sites) next to the
DK line and the runner's own projection, plus a disagreement flag (margin ≥ 5.0, total ≥ 8.0, or Torvik and
Haslametrics ≥ 5.0 apart; these are display thresholds, not fitted). `cbb_card.json`, the ledger, `receipts.json`,
the challengers and the rest of `cbb_card.md` are byte-identical with and without the flag, which is tested. The
CBB card model weight stays 0.

**Forward tests: gaps recorded, preregistrations unchanged.**
- **CBB-S1** (`research/cbb_struct_fix/FORWARD_PREREG.md`) names Torvik `2027_super_sked.csv`, game-level box
  scores with possessions, as its only source. The daily team-ratings snapshots are a different file, so S1 cannot
  read them without breaking its preregistration. It keeps its registered input.
- **Rating stretch** (TEST_PLAN_V3) is not on `main` or on any branch this lane
  can see, so its source rules could not be checked. Nothing was wired. The snapshots can feed it only if its
  frozen text already names them.
