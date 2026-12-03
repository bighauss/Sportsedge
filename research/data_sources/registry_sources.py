"""Model-input source registry (hand-recorded 2026-12-02 America/Chicago).
Freshness = GitHub pushed_at / release asset updated_at from `gh api` (notes/github_meta.json).
Coverage numbers are MEASURED on downloaded samples unless the field says "(listed)", which
means taken from the release asset listing without downloading.  Verdicts:
  DEV      - usable for chronological feature development (as-of safe after the stated filters)
  DEV*     - usable only with the stated assumption / filter, verify before trusting
  GRADING  - results / post-hoc only
  FORWARD  - only useful if captured going forward (no history)
  EXCLUDE  - licence/ToS/robots or owner rule forbids, or leakage cannot be removed
  BLOCKED  - needs a signup / key / payment (owner decision)
PAPER / 0u / NON_COUNTED.  Nothing here is backtested."""
TESTED = "2026-12-02"
S = []


def src(**kw):
    kw.setdefault("tested_date", TESTED)
    kw.setdefault("blocker", None)
    kw.setdefault("adapter", None)
    S.append(kw)


CCBY = "CC BY 4.0 (sportsdataverse data repo DESCRIPTION / docs); upstream ESPN terms apply to the underlying data"

# ------------------------------------------------------------------ PGA
src(id="golfastr_holes", sport="PGA", name="golfastr holes (hole-by-hole scores)", url="https://github.com/array-carpenter/golfastr/releases/tag/holes",
    license="MIT (package LICENSE: YEAR 2026, Ray Carpenter); scores scraped from ESPN golf scoreboard",
    freshness="assets updated 2026-10-15..10-29 (2004-2026 per-year files)", coverage="2025: 330,138 hole rows, 48 events, 868 players; seasons 2004-2026 (listed)",
    timestamped="no (event/round/hole keys only; join golfastr schedules for start_date)",
    leakage="position = FINAL finish; field_avg/vs_field = same-round stats; skill_rating as-of undocumented; win_prob/wpa/hole_order_source use ShotLink tee times",
    tos_robots="GitHub releases via gh; ESPN-scraped upstream. ShotLink-derived columns dropped (owner rule: no pgatour.com automated data)",
    verdict="DEV (scores/par only, prior events only) + GRADING (R1 / FRL, hole results)", adapter="adapters/golfastr.py")
src(id="golfastr_schedules", sport="PGA", name="golfastr schedules", url="https://github.com/array-carpenter/golfastr/releases/tag/schedules",
    license="MIT; ESPN-derived", freshness="2026-10-15", coverage="2025: 49 events (event_id, name, start/end date)", timestamped="dates only",
    leakage="none", tos_robots="gh releases", verdict="DEV (event calendar / join key)", adapter="adapters/golfastr.py")
src(id="golfastr_skill_ratings", sport="PGA", name="golfastr skill_ratings (per-tournament ratings)", url="https://github.com/array-carpenter/golfastr/releases/tag/skill_ratings",
    license="MIT", freshness="2026-12-02", coverage="132,261 rows keyed tournament_id x player (rating, n_rounds); _latest = 4,167 current ratings",
    timestamped="no; keyed by tournament_id", leakage="pre- vs post-event semantics undocumented (first appearance has n_rounds=0, rating=-2.5 prior, suggesting PRE-event) - unverified; _latest is a current snapshot (leakage for history)",
    tos_robots="gh releases", verdict="DEV* only after reproducing the rating from holes to confirm pre-event semantics; otherwise use own prior_rounds()")
src(id="golfastr_pgatour_derived", sport="PGA", name="golfastr shots / tee_times / course_setup / strokes_gained", url="https://github.com/array-carpenter/golfastr",
    license="MIT package, but data from PGA Tour GraphQL (orchestrator.pgatour.com, x-api-key) via update_shotlink.R / update_strokes_gained.R",
    freshness="2026-12-02", coverage="not downloaded", timestamped="n/a", leakage="n/a",
    tos_robots="pgatour.com terms bar automated downloads; owner rule", verdict="EXCLUDE")
src(id="espn_golf_scoreboard", sport="PGA", name="ESPN golf scoreboard JSON (site.api.espn.com/apis/site/v2/sports/golf/pga/scoreboard)",
    url="https://site.api.espn.com/apis/site/v2/sports/golf/pga/scoreboard", license="ESPN terms (unofficial public endpoint)",
    freshness="live", coverage="current/selected event; history already materialised by golfastr", timestamped="fetch time only",
    leakage="live leaderboard; capture before R1 tee times for pregame use", tos_robots="robots.txt returns 403 to curl (cannot verify); keep to low-rate cached fetches",
    verdict="FORWARD (field lists / withdrawals pre-R1) + GRADING")
src(id="otis_golf", sport="PGA", name="OTIS golf downloads", url="(used by the PGA worker in /workspace/pga_hero_grok)", license="see PGA worker notes",
    freshness="n/a", coverage="not re-fetched here (owned by the PGA worker; Albany/Hero analysis not duplicated)", timestamped="n/a", leakage="n/a",
    tos_robots="n/a", verdict="see PGA worker")
src(id="datagolf", sport="PGA", name="DataGolf API", url="https://datagolf.com/api-access", license="paid subscription", freshness="n/a",
    coverage="n/a", timestamped="n/a", leakage="n/a", tos_robots="n/a", verdict="BLOCKED", blocker="paid")

# ------------------------------------------------------------------ CBB
src(id="hoopR_mbb_schedule", sport="CBB", name="hoopR-mbb-data schedules", url="https://github.com/sportsdataverse/hoopR-mbb-data/tree/main/mbb/schedules",
    license=CCBY, freshness="pushed 2026-12-03 (daily)", coverage="2026 season: 6,318 games 2025-11-03..2026-04-07, 86 cols (venue, neutral_site, conference, broadcast)",
    timestamped="start_date UTC (scheduled)", leakage="scores/attendance/status/linescores/records are post-game; current_rank timing unknown -> dropped",
    tos_robots="gh contents API", verdict="DEV (schedule/venue/neutral/rest/travel) + GRADING (results)", adapter="adapters/hoopr_mbb.py")
src(id="hoopR_mbb_box", sport="CBB", name="hoopR-mbb-data team_box / player_box", url="https://github.com/sportsdataverse/hoopR-mbb-data/tree/main/mbb",
    license=CCBY, freshness="pushed 2026-12-03", coverage="2026: team_box 12,598 rows x 59; player_box 196,876 rows x 55 (minutes, starter, did_not_play)",
    timestamped="game_date_time (tz-aware ET)", leakage="post-game; only through prior_rolling (shift 1)",
    tos_robots="gh contents API", verdict="DEV via prior-game rolling (possessions/tempo, rotation & minutes continuity, player availability proxies)", adapter="adapters/hoopr_mbb.py")
src(id="hoopR_mbb_torvik", sport="CBB", name="hoopR-mbb-data torvik/ mirror", url="https://github.com/sportsdataverse/hoopR-mbb-data/tree/main/torvik",
    license="repo CC BY 4.0, but content mirrors barttorvik.com", freshness="fetched upstream 2026-11-03 from a residential IP (README: CloudFront 403s datacenter IPs)",
    coverage="2026_team_results 365 x 45", timestamped="single snapshot", leakage="end-of-season ratings (look-ahead)",
    tos_robots="upstream blocks automated access", verdict="EXCLUDE")
src(id="ncaahoopR_data", sport="CBB", name="lbenz730/ncaahoopR_data", url="https://github.com/lbenz730/ncaahoopR_data", license="NONE (no licence file; ncaahoopR package is MIT)",
    freshness="pushed 2025-12-28", coverage="season folders 2002-03..2025-26 (listed)", timestamped="game dates", leakage="post-game PBP",
    tos_robots="GitHub", verdict="EXCLUDE for redistribution (no licence); hoopR covers the same ESPN PBP with CC BY")
src(id="espn_cbb_injuries", sport="CBB", name="ESPN site injuries (mens-college-basketball)", url="https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball/injuries",
    license="ESPN terms", freshness="live", coverage="0 rows returned at 2026-12-03T04:52Z (endpoint appears unpopulated for NCAA)", timestamped="snapshot timestamp",
    leakage="n/a", tos_robots="robots 403 to curl", verdict="FORWARD (empty today)", adapter="adapters/web_json.py")
src(id="cbbd_api", sport="CBB", name="CollegeBasketballData API", url="https://api.collegebasketballdata.com", license="CBBD terms", freshness="n/a",
    coverage="not tested (401 without key)", timestamped="n/a", leakage="n/a", tos_robots="n/a", verdict="BLOCKED", blocker="free key needs owner signup")

# ------------------------------------------------------------------ NFL
src(id="nflverse_schedules", sport="NFL", name="nflverse games.parquet (schedules)", url="https://github.com/nflverse/nflverse-data/releases/tag/schedules",
    license="CC-BY-4.0", freshness="assets 2026-12-03", coverage="7,548 games 1999-09-12..2027-01-10, 46 cols", timestamped="gameday+gametime ET (scheduled)",
    leakage="scores/result; temp/wind are game-time observations; *_qb_* are actual starters; one unattributed betting line -> all dropped from pregame",
    tos_robots="gh releases", verdict="DEV (rest, roof, surface, div game, coach, referee, stadium) + GRADING", adapter="adapters/nflverse.py")
src(id="nflverse_injuries", sport="NFL", name="nflverse injuries", url="https://github.com/nflverse/nflverse-data/releases/tag/injuries", license="CC-BY-4.0",
    freshness="2026-12-03", coverage="2025: 6,068 rows weeks 1-22; report_status Out 1,382 / Questionable 1,283 / Doubtful 120", timestamped="NO publication time (weekly final report)",
    leakage="final report is pregame by rule, but later corrections are possible and undetectable", tos_robots="gh releases",
    verdict="DEV* (assume available at kickoff; verify vs forward ESPN injury snapshots)", adapter="adapters/nflverse.py")
src(id="nflverse_depth_charts", sport="NFL", name="nflverse depth_charts", url="https://github.com/nflverse/nflverse-data/releases/tag/depth_charts", license="CC-BY-4.0",
    freshness="2026-12-03", coverage="2025: 554,215 rows, 221 distinct pull timestamps 2025-08-03..2026-03-14", timestamped="YES (dt pull time UTC)",
    leakage="low if latest pull strictly before kickoff is used", tos_robots="gh releases", verdict="DEV (QB/OL continuity, starter changes)", adapter="adapters/nflverse.py")
src(id="nflverse_pbp", sport="NFL", name="nflverse pbp / pbp_participation / nextgen_stats / pfr_advstats / ftn_charting / snap_counts",
    url="https://github.com/nflverse/nflverse-data/releases", license="CC-BY-4.0 (FTN charting: CC-BY-SA 4.0 per nflverse docs - verify)", freshness="2026-12-03",
    coverage="ftn 2025: 47,316 plays; snap_counts 2025: 26,613 rows; pbp 1999+ (listed)", timestamped="game keys; ftn date_pulled is a later re-pull (2026-09-22), not as-of",
    leakage="post-game; use prior games only (EPA/success, pace, PROE)", tos_robots="gh releases", verdict="DEV via prior-game aggregation")
src(id="nflverse_officials_rosters", sport="NFL", name="nflverse officials / weekly_rosters / contracts / trades", url="https://github.com/nflverse/nflverse-data/releases",
    license="CC-BY-4.0", freshness="2026-12-03", coverage="officials 22,012 rows 2015-2026; roster_weekly 2025 46,849 rows", timestamped="week keys only",
    leakage="officials assignment published pregame (Thu/Fri) but file is post-hoc; weekly roster status is end-of-week",
    tos_robots="gh releases", verdict="DEV* (referee crew tendencies with prior-season stats only)")
src(id="espn_nfl_injuries", sport="NFL", name="ESPN site injuries (NFL)", url="https://site.api.espn.com/apis/site/v2/sports/football/nfl/injuries", license="ESPN terms",
    freshness="live", coverage="snapshot 2026-12-03T04:52Z: 32 teams, 800 entries with per-entry news timestamps", timestamped="YES (snapshot + entry date)",
    leakage="none when captured forward", tos_robots="robots 403 to curl; low-rate cached", verdict="FORWARD (start capturing daily)", adapter="adapters/web_json.py")

# ------------------------------------------------------------------ CFB
src(id="cfbfastR_games_info", sport="CFB", name="cfbfastR-data schedules/cfb_games_info.csv", url="https://github.com/sportsdataverse/cfbfastR-data/tree/main/schedules",
    license=CCBY + " (CFBD-sourced)", freshness="repo pushed 2026-12-03; file covers 2002-2020", coverage="15,340 games 2002-2020, 22 cols", timestamped="start_date",
    leakage="home/away_post_win_prob and excitement_index are post-game", tos_robots="GitHub", verdict="GRADING / venue history (stale after 2020)")
src(id="sdv_cfb_pbp", sport="CFB", name="sportsdataverse-data cfbfastR_cfb_pbp / espn_cfb_pbp", url="https://github.com/sportsdataverse/sportsdataverse-data/releases",
    license="repo MIT; ESPN/CFBD upstream", freshness="2026-12-03", coverage="cfbfastR pbp 2014+; espn pbp 2004+ (listed, not downloaded)", timestamped="game keys",
    leakage="post-game; prior games only", tos_robots="gh releases", verdict="DEV via prior-game EPA/success/explosiveness (not yet built)")
src(id="sdv_cfb_portal", sport="CFB", name="sportsdataverse-data cfb_team_portal", url="https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/cfb_team_portal",
    license="repo MIT; talent fields likely 247-derived via CFBD (verify)", freshness="2026-12-03", coverage="2,644 team-seasons 2015-2026 (roster_n, transfers in/out, net transfer talent)",
    timestamped="season only", leakage="computation timing undocumented; may include late-window moves", tos_robots="gh releases",
    verdict="DEV* (preseason prior only, early-season weeks)", adapter="adapters/sdv.py")
src(id="cfbd_api", sport="CFB", name="CollegeFootballData API", url="https://api.collegefootballdata.com", license="CFBD terms", freshness="n/a", coverage="not tested",
    timestamped="n/a", leakage="n/a", tos_robots="n/a", verdict="BLOCKED", blocker="free key needs owner signup (returning production, talent, SP+ history)")

# ------------------------------------------------------------------ MLB
src(id="mlb_statsapi", sport="MLB", name="MLB Stats API schedule (hydrate=probablePitcher,weather,venue)", url="https://statsapi.mlb.com/api/v1/schedule",
    license="MLBAM copyright; response points to gdx.mlb.com/components/copyright.txt (not retrievable this pass); commonly quoted terms: individual, non-commercial, non-bulk use only",
    freshness="live", coverage="sample day 2025-06-01: 15 games", timestamped="fetch time only",
    leakage="historical: leagueRecord includes the game (dropped); probablePitcher = actual starter; weather = game-time obs -> post_hoc_risk", tos_robots="robots.txt 404",
    verdict="FORWARD (probables/lineups/weather captured pregame) + GRADING; historical pulls only as GRADING", adapter="adapters/web_json.py",
    blocker="non-commercial terms - owner to confirm use is personal research")
src(id="sdv_mlb_statcast", sport="MLB", name="sportsdataverse-data mlb_statcast", url="https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/mlb_statcast",
    license="repo MIT; Baseball Savant/MLBAM upstream", freshness="2026-12-03", coverage="2015+ per-season (~75 MB parquet each, listed)", timestamped="game_date",
    leakage="post-game; prior games only", tos_robots="gh releases", verdict="DEV via prior-game pitch quality (stuff/whiff/xwOBA) for starters & bullpen")
src(id="sdv_mlb_schedule_parks", sport="MLB", name="sportsdataverse-data mlb_schedules + mlb_parks", url="https://github.com/sportsdataverse/sportsdataverse-data/releases",
    license="repo MIT", freshness="2026-12-03", coverage="schedule 2025: 2,995 games; parks 1,503 venue-seasons 2001-2026 (dimensions, elevation, azimuth, roof)",
    timestamped="game_datetime", leakage="schedule scores post-game; parks static", tos_robots="gh releases", verdict="DEV (park factors, roof, azimuth x wind)", adapter="adapters/sdv.py")
src(id="chadwick_register", sport="MLB", name="chadwickbureau/register", url="https://github.com/chadwickbureau/register", license="ODC-By 1.0",
    freshness="2026-12-02", coverage="people-0.csv 32,966 rows (MLBAM/Retro/BBRef/FanGraphs ids)", timestamped="n/a", leakage="none", tos_robots="GitHub", verdict="DEV (id crosswalk)")
src(id="retrosheet", sport="MLB", name="chadwickbureau/retrosheet (event files, game logs)", url="https://github.com/chadwickbureau/retrosheet",
    license="Retrosheet notice (free use with attribution statement)", freshness="2026-11-12", coverage="default-branch gamelog/ has only GLAS/GLDV/GLLC/GLWC/GLWS; regular-season GL files not at that path (GL2024 404)",
    timestamped="game dates", leakage="post-game", tos_robots="GitHub", verdict="GRADING / long history (needs path fix)")
src(id="pybaseball", sport="MLB", name="pybaseball", url="https://github.com/jldbc/pybaseball", license="MIT (tool; data owners' terms apply)", freshness="2026-01-04",
    coverage="tool", timestamped="n/a", leakage="FanGraphs season leaderboards are end-of-season", tos_robots="scrapes Savant/FanGraphs/BBRef - their ToS/robots apply", verdict="tool only; prefer sdv statcast releases")
src(id="boxball", sport="MLB", name="droher/boxball", url="https://github.com/droher/boxball", license="Apache-2.0 (Retrosheet/Lahman content)", freshness="2026-05-20",
    coverage="not downloaded", timestamped="game dates", leakage="post-game", tos_robots="GitHub", verdict="GRADING / history")
src(id="meteostat", sport="ALL", name="meteostat (hourly station obs)", url="https://github.com/meteostat/meteostat-python", license="library MIT; data CC BY-NC 4.0 per meteostat docs (non-commercial; verify)",
    freshness="2026-11-11", coverage="not tested", timestamped="hourly obs", leakage="observations, not forecasts (game-time obs = mild leakage)", tos_robots="bulk host not checked",
    verdict="DEV* (outdoor MLB/NFL/CFB wind/temp) - owner to confirm non-commercial use")
src(id="open_meteo", sport="ALL", name="Open-Meteo archive / historical-forecast API", url="https://archive-api.open-meteo.com", license="CC BY 4.0 data; AGPL server",
    freshness="live", coverage="not fetched", timestamped="yes", leakage="historical-forecast API would be leak-free", tos_robots="robots.txt disallows -> not used", verdict="EXCLUDE (robots)")
src(id="noaa_ncei", sport="ALL", name="NOAA NCEI ISD / access services", url="https://www.ncei.noaa.gov", license="US public domain",
    freshness="n/a", coverage="not fetched", timestamped="hourly obs", leakage="observations", tos_robots="robots.txt: Disallow /data* (bulk paths)", verdict="EXCLUDE via web (robots); revisit via NOAA's sanctioned bulk channels")
src(id="nws_api", sport="ALL", name="api.weather.gov forecasts", url="https://api.weather.gov", license="US public domain", freshness="live", coverage="not fetched",
    timestamped="forecast issue time", leakage="none (true forecasts)", tos_robots="robots.txt: Disallow / for all agents", verdict="EXCLUDE (robots)")

# ------------------------------------------------------------------ NBA
src(id="sdv_nba_injury_report", sport="NBA", name="sportsdataverse-data nba_stats_injury_report (official NBA injury report)",
    url="https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/nba_stats_injury_report", license="repo MIT; NBA official report upstream",
    freshness="2026-12-03", coverage="2025: 215,095 rows, 2,050 report times 2024-10-21..2025-07-20; seasons 2019-2026 (listed)", timestamped="YES (report_datetime, ET)",
    leakage="none after report_utc < tip filter (33,747 post-tip/ambiguous rows dropped in 2025)", tos_robots="gh releases",
    verdict="DEV (best as-of injury source found; late-scratch timing)", adapter="adapters/sdv.py")
src(id="hoopR_nba_data", sport="NBA", name="hoopR-nba-data", url="https://github.com/sportsdataverse/hoopR-nba-data", license=CCBY, freshness="2026-12-02",
    coverage="not downloaded (ESPN schedules/box/pbp)", timestamped="game dates", leakage="post-game", tos_robots="GitHub", verdict="DEV via prior games")
src(id="shufinskiy_nba_data", sport="NBA", name="shufinskiy/nba_data (pbp, shot detail, pbpstats)", url="https://github.com/shufinskiy/nba_data", license="Apache-2.0",
    freshness="2026-11-06", coverage="not downloaded", timestamped="game keys", leakage="post-game", tos_robots="GitHub", verdict="DEV via prior games (lineup/on-off)")
src(id="nba_api", sport="NBA", name="swar/nba_api", url="https://github.com/swar/nba_api", license="MIT (tool); stats.nba.com terms apply", freshness="2026-11-25",
    coverage="tool", timestamped="n/a", leakage="n/a", tos_robots="stats.nba.com blocks many datacenter IPs", verdict="tool only")

# ------------------------------------------------------------------ NHL
src(id="sdv_nhl_pregame_snapshots", sport="NHL", name="sportsdataverse-data nhl_pregame_snapshots (injuries + probable goalies)",
    url="https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/nhl_pregame_snapshots", license="repo MIT; ESPN upstream", freshness="2026-12-03",
    coverage="2027 only: 716 rows, 59 games 2026-11-25..12-01", timestamped="YES (valid_from)", leakage="26% of rows captured AFTER puck drop -> dropped (188)",
    tos_robots="gh releases", verdict="FORWARD (history starts 2026-11-25; probable goalie is the key NHL input)", adapter="adapters/sdv.py")
src(id="nhle_api", sport="NHL", name="NHL api-web (schedule, boxscore, pbp)", url="https://api-web.nhle.com/v1/schedule/{date}", license="NHL terms (unofficial public API)",
    freshness="live", coverage="sample week 2026-01-22..28: 51 games", timestamped="startTimeUTC", leakage="scores/state post-game (not parsed)",
    tos_robots="robots: User-agent * Allow /, Content-Signal ai-train=no (research use only)", verdict="DEV (schedule, back-to-backs, travel) + GRADING", adapter="adapters/web_json.py")
src(id="hockeyR_data", sport="NHL", name="danmorse314/hockeyR-data", url="https://github.com/danmorse314/hockeyR-data", license="NONE", freshness="pushed 2024-06-25",
    coverage="stale", timestamped="n/a", leakage="n/a", tos_robots="GitHub", verdict="EXCLUDE (no licence, stale)")
src(id="fastRhockey_data", sport="NHL", name="sportsdataverse/fastRhockey-data", url="https://github.com/sportsdataverse/fastRhockey-data", license="NOASSERTION (LICENSE file present)",
    freshness="pushed 2026-09-01, ARCHIVED", coverage="nhl_schedule_master + pbp (not downloaded)", timestamped="game keys", leakage="post-game", tos_robots="GitHub", verdict="GRADING / history only (archived)")

# ------------------------------------------------------------------ hubs
src(id="huggingface_hub", sport="ALL", name="Hugging Face datasets (search API)", url="https://huggingface.co/datasets", license="per dataset",
    freshness="2026-12-02 search", coverage="notes/hf_search.txt: mostly re-uploads (nfl-stats, statcast, nba game logs) or odds uploads by minmaxxxer/SmartStake already covered by odds_sources",
    timestamped="varies", leakage="unknown provenance", tos_robots="public API", verdict="prefer upstream (nflverse/sdv) - no unique model input found")
src(id="kaggle_hub", sport="ALL", name="Kaggle datasets", url="https://www.kaggle.com/datasets", license="per dataset", freshness="n/a", coverage="not downloaded",
    timestamped="n/a", leakage="n/a", tos_robots="download requires a Kaggle account / API token", verdict="BLOCKED", blocker="Kaggle account + API token (owner signup)")
