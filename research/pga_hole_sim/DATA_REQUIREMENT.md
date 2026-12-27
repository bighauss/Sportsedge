# What the PGA challenger needs before it can be validated (Dec 26, 2026). PAPER / 0u

**State:** the engine, pricing and skill code are proven on synthetic data only. No real golf score has been
used. Validation is blocked on data permission, not on code.

## Tables

`rounds` (one row per golfer and completed round)

| Field | Needed | Note |
|---|---|---|
| event_id, player_id, course_id | yes | provider-native ids, stable across seasons |
| event_end | yes | date the last round finished; the point-in-time filter uses it |
| round | yes | 1-4 |
| strokes | yes | integer, completed rounds only |
| wave | useful | 0/1 tee-time half for rounds 1-2; without it the wave effect is off |

`events`: event_id, event_start, event_end, course_id, rounds, cut_after (0 = no cut), cut_top, cut_within
(blank if none), optional par3_holes and par5_holes. The cut rule must come from the event, never from a guess.

`results`: event_id, player_id, status in FINISHED, CUT, MDF, WD, DQ for **every** golfer who teed off.
A missing round is not proof of a missed cut, so this column has to be sourced.

`holes` (for birdie and bogey markets): event_id, event_end, course_id, round, hole, par, player_id, strokes.

**Seasons:** at least five consecutive ones: two of history, one or more for settings, two for a single
holdout (about 40 stroke-play events a season). The split and pass rule are fixed in `PREREG_real_data.md`.

**What each piece unlocks:**

| Data | Seasons | Unlocks |
|---|---|---|
| `rounds` + `events` + `results`, every starter in the field | 5+ consecutive, latest two complete | the preregistered test: make cut, top 20, matchups. Also winner, top 5/10/40, first-round leader and round score as reported extras |
| + `holes` with par, same events | 2+ before the holdout | fitted birdie, bogey and hole-difficulty shares in place of the assumed ones; birdie and bogey markets |
| + tee time or wave for rounds 1-2, with the time it was published | same as `rounds` | the wave effect. Without it that term is 0 |
| + withdrawals by round in `results` | same as `rounds` | a real withdrawal rate; today it is 0 unless the caller supplies one |
| Strokes gained by golfer and **round or event** | same as `rounds` | a challenger skill input only. Not needed for validation; a season average is not usable |
| DraftKings pre-event prices with capture time, and the live golf rules page | from now on | any comparison with the market. Nothing before that |

## Sources checked Dec 26 (licence files read at raw.githubusercontent.com or by public clone)

| Source | What it has | Licence found | Decision |
|---|---|---|---|
| `array-carpenter/golfastr` releases (also on CRAN) | Closest match found: hole scores with par since 2004, tee times, course setup, shots since 2012, strokes gained by season since 2019 | MIT, package only | HOLD: see "golfastr in detail" |
| Kaggle `robikscube/pga-tour-golf-data-20152022`, copied in `bennettwick/pga-sponsor-dashboard` | 36,864 golfer-event rows, 2015-2022, event level (not round level), with strokes gained | CC0 stated by the uploader; copy has no licence file. Credited to Advanced Sports Analytics | HOLD: the uploader is not the origin, and strokes gained points to tour (ShotLink) data |
| `peteowen1/pinhighverse` release `data-v1` | Title says 89,619 rounds, 2021-2026 | MIT only in the R package folder; no data licence; the architecture note names ShotLink. Release page not readable here (fetch limit) | HOLD |
| `btatkinson/golf_scraper`, `codyheiser/pga-data`, `dapotter/Golf-score-predictor`, `brandonmoeri/pga-analysis`, `lucasgwartz/Masters` | Tour-site scrapers or extracts | No LICENSE file found | HOLD |
| `Query-farm/vgi-golf` | A query tool, no data files relied on | MIT for the code | Not a data source |
| `rpruim/Lock5Data` MastersGolf | 20 golfers, one event | GPL-2 | Too small |
| SportsDataverse data releases | README lists no golf | CC BY 4.0 | No golf |

**Result: none qualifies.** No golf data file was downloaded.

## golfastr in detail (read Dec 26 at raw.githubusercontent.com, main branch, version 0.3.0)

Base address of every file below: `https://raw.githubusercontent.com/array-carpenter/golfastr/main/`

| Hosted table | Seasons | Granularity | Where the package's own files say it comes from |
|---|---|---|---|
| `load_strokes_gained` | 2019 to now (`data-raw/update_strokes_gained.R`) | **one row per player and season**: per-round averages of six categories and the number of measured rounds (`man/load_strokes_gained.Rd`). No event or round rows | PGA Tour's GraphQL host, with a key the script says is taken from the pgatour.com JavaScript |
| `load_shots` | 2012 to now (`README.md`, `NEWS.md`) | one row per stroke, with lie and distance; events without ShotLink are left out (`man/load_shots.Rd`) | same host, "PGA Tour's shot tracking feed" (`data-raw/update_shotlink.R`) |
| `load_tee_times`, `load_course_setup` | season files; first season not stated in the help pages | golfer by round; hole by round with par and yardage | same script and host |
| `load_holes` | 2004 to now | golfer, round, hole, par, score, full field | ESPN's golf API (`README.md`, `man/load_holes.Rd`) |
| `load_leaderboard` | completed tournaments; first season not stated | golfer by event: position, total, status (`README.md`) | ESPN's golf API |

**Decision: HOLD.** Reasons:

1. `LICENSE` is two lines (year 2026, copyright holder Ray Carpenter) and `DESCRIPTION` says MIT. That covers
   his package. No file read here says that ESPN or the PGA Tour allowed the data to be republished, and there
   is no separate data licence or notice at the usual names.
2. The build scripts show automated collection from the Tour's website backend and from ESPN. The Tour's terms
   pages turned up in search but their text could not be read here (host refused), so no permission is
   established. That is a missing permission, not a finding that the use is forbidden.
3. The owner has ESPN turned off, and the plan allows ESPN-derived tables only from SportsDataverse releases.
4. Even with permission the strokes-gained table would not serve as a model input: a season average is replaced
   as the season goes on, so it holds results from after the event being predicted. Only strokes gained rebuilt
   from `load_shots` by event could be point in time. The `win_prob` and `skill_rating` columns in the hole files
   are another model's output and must be dropped.
5. No table states the cut rule, so `events` would still need a second source.

Only text files were read: licence, README, NEWS, DESCRIPTION, help pages and build scripts. No data file and no
R data object was downloaded.

## What would unlock it (any one)

1. The owner permits ESPN's undocumented golf JSON for private research. `docs/PGA_DATA_SOURCES.md` already
   records about 451,000 rounds, 444,000 with hole scores (2001-2025), and `research/pga_data/capture.py`
   exists. It lacks status, cut rule, course and par, so `events` and `results` need a second source.
2. golfastr's hosted files, if both questions are settled: ESPN (holes, leaderboard) and the PGA Tour (tee times,
   shots). Permission from the package author alone settles neither. The cut rule still needs a source.
3. A licensed export the owner already has the right to use, in the tables above.
4. Hosts with clear terms, such as Wikipedia (CC BY-SA), give final results and cut lines only.
