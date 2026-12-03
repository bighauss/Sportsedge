"""Hand-recorded facts per source (tested 2026-12-02 America/Chicago).
Measured coverage is joined in by make_registry.py from normalized/coverage_all.csv;
nothing here is estimated - where a value was not measured it says so."""
TESTED = "2026-12-02"

S = []


def src(**kw):
    kw.setdefault("tested_date", TESTED)
    S.append(kw)


# ---------------------------------------------------------------- named in the brief
src(id="jdsb123_ncaam_oddsapi", name="JDSB123/ncaam-historical-data",
    url="https://github.com/JDSB123/ncaam-historical-data", access="git clone --depth 1 (commit b8c207c, 2026-01-09, 330 MB)",
    license="NONE (no LICENSE file). Content is The Odds API historical snapshots (paid upstream). Research inspection only; do not redistribute or commit raw rows.",
    tos_robots="GitHub public repo; GitHub ToS. Upstream The Odds API terms govern the odds data.", rate_limits="n/a (one clone)",
    auth="none", tested_result="OK - cloned and fully parsed",
    sports=["CBB"], adapter="adapters/jdsb123_oddsapi.py", build_key="jdsb123_ncaam_oddsapi",
    raw_files=["github/JDSB123_ncaam-historical-data/odds/normalized/odds_consolidated_canonical.csv",
               "github/JDSB123_ncaam-historical-data/odds/normalized/odds_h1_archive_matchups.csv"],
    fields="event_id (Odds API id), commence_time, home_team, away_team, *_canonical, bookmaker, bookmaker_title, bookmaker_last_update, spread, spread_price, spread_home_price, spread_away_price, total, total_over_price, total_under_price, moneyline_home_price, moneyline_away_price, h1_spread*, h1_total*, is_march_madness, timestamp (snapshot time), game_date, season",
    provenance="per-book snapshot (Odds API historical endpoint); one snapshot per game+book; timestamp always < commence (median 4.9 min, max 489 min before). NOT a verified close: it is the last snapshot the uploader pulled.",
    close_trust="snapshot_pre_commence", markets=["spread", "total", "moneyline", "h1 spread", "h1 total"],
    defects=["FG prices only through season 2023 in consolidated file; 2024-25 prices via h1_archive_matchups; 2026 lines only (no prices)",
             "spread_price -100000 sentinel rows (rejected by validator)", "~16% of games have a team spelling not in the ESPN index pre-alias (aliases added; Hartford/St Francis BKN/St Francis PA/LIU Brooklyn left unmapped)",
             "some 2026 snapshots taken ~6 h before tip (e.g. 2026-01-06T19:50Z for 01-07 tips) - lead time varies"],
    verdict_dev="USABLE (research only): DK CBB FG spread/total 2021-2026, DK H1 2024-2025 with prices; label = pre-tip snapshot, not close",
    verdict_eval="USABLE as an independent (non-ESPN) DK snapshot for CBB seasons 2021-2025, all pre-holdout")

src(id="cbbd_api", name="CollegeBasketballData.com API /lines",
    url="https://api.collegebasketballdata.com/lines", access="HTTPS JSON API",
    license="CBBD terms (free tier for personal/research)", tos_robots="robots fetched (raw/web/robots/api.collegebasketballdata.com.txt)",
    rate_limits="free tier 1,000 calls/month shared with CFBD; up to 3,000 games per call", auth="Bearer API key - requires email signup",
    tested_result="BLOCKED: 401 'Register for a free API key'. Signup not performed (brief forbids creating accounts). Web CSV exporter (collegebasketballdata.com/exporter/lines) is a JS app - needs a browser to verify.",
    sports=["CBB"], fields="(docs) provider, spread, overUnder, homeMoneyline, awayMoneyline, spreadOpen, overUnderOpen", provenance="per provider open + final; no timestamps per docs",
    close_trust="unknown (not inspected)", markets=["spread", "total", "moneyline"],
    verdict_dev="UNKNOWN - blocked on free key (user signup)", verdict_eval="UNKNOWN", blocker="free API key requires the user to sign up; repo already expects CBBD_API_KEY")

src(id="sportsbookreview_com", name="SportsbookReview.com betting-odds pages",
    url="https://www.sportsbookreview.com/betting-odds/ncaa-basketball/", access="HTML (__NEXT_DATA__ JSON)",
    license="proprietary", tos_robots="robots.txt allows /betting-odds/; Terms of Use prohibit 'data mining, robots, or similar data gathering and extraction tools'",
    rate_limits="n/a", auth="none", tested_result="2 pages fetched as a spot check (HTTP 200; per-book opening + current lines incl. DraftKings, no timestamps). Bulk collection BLOCKED by ToS - stopped.",
    sports=["CBB", "NFL", "NBA", "MLB", "NHL", "CFB"], provenance="opening + 'current' (archived final) per book, untimed", close_trust="archived_final_untimed",
    markets=["spread", "total", "moneyline"], verdict_dev="NOT USABLE (ToS)", verdict_eval="NOT USABLE (ToS)", blocker="ToS forbids automated extraction")

src(id="sbr_via_beckettrj", name="beckettrj/sportsbook-scraper2", url="https://github.com/beckettrj/sportsbook-scraper2",
    access="git clone", license="MIT (repo); data scraped from sportsbookreview.com", tos_robots="GitHub", rate_limits="n/a", auth="none",
    tested_result="OK - parsed", sports=["CBB"], adapter="adapters/sbr_beckettrj.py", build_key="sbr_via_beckettrj",
    raw_files=["github/beckettrj_sportsbook-scraper2/data"],
    fields="per team row: date, team, rotation, per-book {book}_opening_total / {book}_total (+ prices) for 2nd-half totals",
    provenance="SBR opening + last listed per book, untimed", close_trust="archived_final_untimed", markets=["h2 total"],
    defects=["only 2022-11-07..2022-11-17", "2nd-half totals only"],
    verdict_dev="NOT USEFUL (11 days, 2H totals only)", verdict_eval="NOT USEFUL")

src(id="anadttallem_ncaa", name="AnadTtallem/NCAA-Betting-Data", url="https://github.com/AnadTtallem/NCAA-Betting-Data",
    access="git clone", license="none", tos_robots="GitHub", rate_limits="n/a", auth="none",
    tested_result="OK - inspected; contains end-of-season Barttorvik ratings 2013-2025 and aggregated ATS text tables; NO per-game odds",
    sports=["CBB"], provenance="n/a", close_trust="n/a", markets=[], verdict_dev="NOT USABLE (no game odds; end-of-season ratings leak future info)", verdict_eval="NOT USABLE")

src(id="hoopsapi", name="hoopsapi.com", url="https://hoopsapi.com", access="REST API", license="commercial",
    tos_robots="robots.txt disallows /api/", rate_limits="free tier 10 requests/day", auth="API key via signup",
    tested_result="BLOCKED: key requires signup; history requires paid Data plan (EUR 100/mo); books listed 1xbet, betway, fanduel, pinnacle, smarkets, unibet (no DraftKings)",
    sports=["NBA", "CBB?"], provenance="unknown", close_trust="unknown", markets=[], verdict_dev="NOT USABLE (paid/signup)", verdict_eval="NOT USABLE", blocker="signup + paid history")

src(id="oddsportal", name="OddsPortal", url="https://www.oddsportal.com", access="HTML", license="proprietary",
    tos_robots="robots.txt disallows historical season URLs (*-2024* etc.); ToS forbids scraping without consent", rate_limits="n/a", auth="none",
    tested_result="BLOCKED by robots.txt + ToS; only robots/terms fetched", sports=["all"], provenance="n/a", close_trust="n/a", markets=[],
    verdict_dev="NOT USABLE", verdict_eval="NOT USABLE", blocker="robots + ToS")

src(id="sameodds", name="SameOdds", url="https://sameodds.com", access="JSON (/today/data.json)", license="data licensed from commercial providers",
    tos_robots="ToS forbids automated bulk copying; robots disallows /search", rate_limits="n/a", auth="none",
    tested_result="Only /today/data.json open (390 games, current daily window, incl. NCAAB DraftKings, Odds-API-style keys). No history.",
    sports=["CBB", "NBA", "NFL", "NHL", "MLB"], provenance="current snapshot", close_trust="n/a", markets=["spread", "total", "moneyline"],
    verdict_dev="NOT USABLE for history (ToS; current-day only)", verdict_eval="NOT USABLE", blocker="ToS forbids bulk copying; no archive")

src(id="covers", name="Covers.com", url="https://www.covers.com", access="HTML", license="proprietary",
    tos_robots="Terms forbid reproducing/downloading/copying beyond personal use; deep linking prohibited", rate_limits="n/a", auth="none",
    tested_result="BLOCKED by ToS; only robots/terms fetched", sports=["all"], provenance="n/a", close_trust="n/a", markets=[],
    verdict_dev="NOT USABLE", verdict_eval="NOT USABLE", blocker="ToS")

src(id="theoddsgap_sample_week", name="The Odds Gap free sample week", url="https://theoddsgap.com/api/odds-export.csv",
    access="one HTTPS CSV download (240 MB, 1,248,140 lines); HF mirror theoddsgap/us-sports-betting-odds-sample-week",
    license="free research use with attribution (site terms); HF mirror CC BY-NC 4.0; no bulk scraping/resale",
    tos_robots="robots.txt allows /api/odds-export.csv", rate_limits="downloaded once", auth="none for the sample; full history (from 2026-06-04) is paid ($25/mo)",
    tested_result="OK - downloaded once and parsed", sports=["NFL", "CFB", "NBA", "NHL", "MLB"], adapter="adapters/theoddsgap_sample.py",
    build_key="theoddsgap_sample_week", raw_files=["web/theoddsgap.com/api_odds-export-csv__4da705da757d3b0d.body"],
    fields="snapshot_ts, sport, away, home, commence_time, market(ml/spread/total), side, line, book, american_odds, devig_fair_prob, best_price_flag, game_id",
    provenance="every scan per book with snapshot_ts (true timestamped snapshots)", close_trust="snapshot_pre_commence (pre-commence scans); later scans 'unknown'",
    markets=["spread", "total", "moneyline"], defects=["one week only (2026-10-19..25 scans)", "NCAAB not present"],
    verdict_dev="TOO SHORT for development", verdict_eval="USABLE as an independent timestamped DK reference for one week (Oct 2026) in NFL/CFB/NBA/NHL")

src(id="betwatch", name="betwatch.io", url="https://betwatch.io", access="web app", license="proprietary",
    tos_robots="ToS forbids bulk collection by scripts or bots", rate_limits="n/a", auth="login for full board",
    tested_result="BLOCKED by ToS/login; only robots/terms fetched", sports=["all"], provenance="n/a", close_trust="n/a", markets=[],
    verdict_dev="NOT USABLE", verdict_eval="NOT USABLE", blocker="ToS + login")

src(id="sportsbookreviewsonline", name="SportsbookReviewsOnline (SBRO) archives", url="https://www.sportsbookreviewsonline.com/scoresoddsarchives/",
    access="HTML/xlsx (historically)", license="unstated", tos_robots="robots fetched", rate_limits="n/a", auth="none",
    tested_result="Site returns HTTP 404 for / and /scoresoddsarchives/ (2026-12-02). Only reachable via third-party mirrors (finned-tech, cviax).",
    sports=["NFL", "NBA", "NHL", "MLB", "CBB", "CFB"], provenance="n/a", close_trust="n/a", markets=[], verdict_dev="see mirrors", verdict_eval="see mirrors")

# ---------------------------------------------------------------- additional GitHub
src(id="sbro_via_finned_tech", name="finned-tech/sportsbookreview-scraper (SBRO mirror)", url="https://github.com/finned-tech/sportsbookreview-scraper",
    access="git clone", license="MIT (repo); data from sportsbookreviewsonline.com", tos_robots="GitHub", rate_limits="n/a", auth="none",
    tested_result="OK - parsed", sports=["NFL", "NBA", "NHL", "MLB", "CBB?"], adapter="adapters/sbro_finned.py", build_key="sbro_via_finned_tech",
    raw_files=["github/finned-tech_sportsbookreview-scraper/data"],
    fields="date, season, home/away team, scores, home/away open & close spread/total/ML, 2H fields",
    provenance="SBRO 'open' and 'close' columns; book unnamed (historically a mix of offshore/Vegas books)", close_trust="asserted_close_untimed",
    markets=["spread", "total", "moneyline"], defects=["2H fields mis-parsed - skipped", "NHL 0.0 puck-line placeholders dropped", "55 impossible prices rejected"],
    verdict_dev="USABLE as unattributed open/close history (not DK)", verdict_eval="weak (unattributed book)")

src(id="nflverse_nfldata", name="nflverse/nfldata games.csv", url="https://github.com/nflverse/nfldata", access="git clone",
    license="NONE in repo", tos_robots="GitHub", rate_limits="n/a", auth="none", tested_result="OK - parsed", sports=["NFL"],
    adapter="adapters/nflverse_games.py", build_key="nflverse_nfldata_games", raw_files=["github/nflverse_nfldata/games.csv"],
    fields="game_id, season, gameday, gametime, home/away team, scores, spread_line (+ = home favoured), total_line, home/away_moneyline, spread/total odds, espn id",
    provenance="closing line asserted by maintainers; book unnamed", close_trust="asserted_close_untimed", markets=["spread", "total", "moneyline"],
    verdict_dev="USABLE (unattributed close 1999-2026; prices from 2006)", verdict_eval="weak (unattributed)")

# ---------------------------------------------------------------- Kaggle
src(id="archangel0x01_kaggle", name="archangel0x01 NFL / MLB sportsbook odds (Kaggle)",
    url="https://www.kaggle.com/datasets/archangel0x01/nfl-sportsbook-odds-and-results ; .../mlb-sportsbook-odds-and-results",
    access="Kaggle public API download (anonymous)", license="MIT (uploader-asserted); 'scraped Oct 2026 from publicly accessible odds comparison sites'",
    tos_robots="Kaggle ToS", rate_limits="n/a", auth="none", tested_result="OK - downloaded and parsed", sports=["NFL", "MLB"],
    adapter="adapters/archangel_kaggle.py", build_key="archangel0x01_kaggle",
    raw_files=["kaggle/archangel0x01_nfl-sportsbook-odds-and-results/files/bookmaker_odds.csv",
               "kaggle/archangel0x01_mlb-sportsbook-odds-and-results/files/bookmaker_odds.csv"],
    fields="bookmaker_odds: game_id, bookmaker, market, price_type(open/close/last_listed), line (home), home/away/over/under decimal + american; games: season, date, start_time_utc, teams, scores by quarter",
    provenance="provider catalogue identical to ESPN core odds providers (ESPN BET, Caesars by state, numberFire, TeamRankings, Consensus, Westgate) => likely ESPN-derived; see cross-check",
    close_trust="asserted_close_untimed (close), archived_final_untimed (last_listed)", markets=["spread", "total", "moneyline"],
    defects=["AccuScore/numberFire/TeamRankings/Consensus are not sportsbooks - mapped to consensus:* keys",
             "'DraftKings (old)' kept separate from 'DraftKings'", "one Caesars Sportsbook moneyline pair far from every other book on the same game (stale/mis-keyed row)"],
    verdict_dev="USABLE with care: DK NFL close 2023/2025/2026 (few hundred games), DK MLB 2026 open+close", verdict_eval="NOT independent of ESPN if cross-check confirms derivation")

src(id="archangel0x01_line_history", name="archangel0x01 line_history (TeamRankings consensus)", url="(same Kaggle datasets)",
    access="Kaggle", license="MIT (uploader-asserted)", tos_robots="Kaggle ToS", rate_limits="n/a", auth="none", tested_result="OK - parsed",
    sports=["NFL", "MLB"], adapter="adapters/archangel_kaggle.py (_line_history)", build_key="archangel0x01_line_history",
    raw_files=["kaggle/archangel0x01_nfl-sportsbook-odds-and-results/files/line_history.csv",
               "kaggle/archangel0x01_mlb-sportsbook-odds-and-results/files/line_history.csv"],
    fields="game_id, bookmaker, market, sequence, quote_time_utc, line, decimal + american prices",
    provenance="timestamped quote sequence; only provider is 'TeamRankings consensus' (a consensus, NOT a book); 0% of quotes after start",
    close_trust="snapshot_pre_commence", markets=["spread", "total", "moneyline"],
    verdict_dev="USABLE as timestamped CONSENSUS line movement (NFL 2017-2023, MLB 2018-2023)", verdict_eval="consensus only - never DK")

src(id="archangel0x01_cbb", name="archangel0x01 NBA/NHL/college basketball results and odds (Kaggle)",
    url="https://www.kaggle.com/datasets/archangel0x01/nba-nhl-and-college-basketball-results-and-odds", access="Kaggle", license="MIT (uploader-asserted)",
    tos_robots="Kaggle ToS", rate_limits="n/a", auth="none", tested_result="OK - parsed CBB moneylines", sports=["CBB"],
    adapter="adapters/archangel_kaggle.py", build_key="archangel0x01_kaggle",
    fields="closing_odds: game_id, bookmaker, market, home/draw/away decimal odds, last_update_utc",
    provenance="OddsPortal-style European/offshore books; no tip times", close_trust="asserted_close_untimed", markets=["moneyline"],
    defects=["no DraftKings", "only ~37% of 103k NCAA games 2008-2026 have odds", "1x2 rows skipped"],
    verdict_dev="LIMITED (non-US books ML)", verdict_eval="LIMITED")

src(id="cviaxmiwnptr_nba", name="cviaxmiwnptr NBA betting data 2007-2026 (Kaggle)",
    url="https://www.kaggle.com/datasets/cviaxmiwnptr/nba-betting-data-october-2007-to-june-2024", access="Kaggle", license="CC0",
    tos_robots="Kaggle ToS", rate_limits="n/a", auth="none", tested_result="OK - parsed", sports=["NBA"], adapter="adapters/misc_kaggle.py:load_cviax",
    build_key="cviaxmiwnptr_nba", raw_files=["kaggle/cviaxmiwnptr_nba-betting-data-october-2007-to-june-2024/files/nba_2008-2026.csv"],
    fields="season, date, away, home, scores by quarter, whos_favored, spread (unsigned), total, moneyline_away/home, h2_spread (unsigned), h2_total, id_spread, id_total",
    provenance="era-dependent: SBRO (early), ESPN (later), SBR median (latest) per README - mapped to unattributed:sbro / unattributed:espn / consensus:sbr_median",
    close_trust="asserted_close_untimed", markets=["spread", "total", "moneyline", "h2 total"], defects=["h2 spread unsigned - skipped (19,822)"],
    verdict_dev="USABLE (unattributed/consensus, not DK)", verdict_eval="weak")

src(id="spreadspoke_nfl", name="tobycrabtree NFL scores and betting data (spreadspoke)", url="https://www.kaggle.com/datasets/tobycrabtree/nfl-scores-and-betting-data",
    access="Kaggle", license="CC BY-NC-SA", tos_robots="Kaggle ToS", rate_limits="n/a", auth="none", tested_result="OK - parsed", sports=["NFL"],
    adapter="adapters/misc_kaggle.py:load_spreadspoke", build_key="spreadspoke_nfl",
    fields="schedule_date, schedule_season, schedule_week, schedule_playoff, team_home, score_home, score_away, team_away, team_favorite_id, spread_favorite, over_under_line, stadium, weather_*", provenance="line per game, book unnamed, no timestamp; no prices",
    close_trust="asserted_close_untimed", markets=["spread", "total"], verdict_dev="USABLE (unattributed)", verdict_eval="weak")

src(id="mgm_via_yahoo", name="caseydurfee MGM Grand NBA/NFL betting data", url="https://www.kaggle.com/datasets/caseydurfee/mgm-grand-nba-betting-data",
    access="Kaggle", license="CC BY-SA", tos_robots="Kaggle ToS", rate_limits="n/a", auth="none", tested_result="OK - parsed", sports=["NBA", "NFL"],
    adapter="adapters/misc_kaggle.py:load_mgm", build_key="mgm_via_yahoo", fields="game_id, game_date, away_team, home_team, pregame_odds, total_over/under points+odds+stake%+wager%+won, money_away/home odds+stake%+wager%, spread_away/home points+odds+stake%+wager%",
    provenance="BetMGM odds scraped from Yahoo Sports JSON; uploader asserts closing-line for NFL only (NBA: 'pregame odds'); includes bet/stake %; untimed", close_trust="NFL asserted_close_untimed; NBA archived_final_untimed", markets=["spread", "total", "moneyline"],
    verdict_dev="USABLE (named book BetMGM, 2021-2026)", verdict_eval="USABLE as non-DK book comparison")

src(id="propline_props_kaggle", name="andyt338 graded player props MLB/NFL (PropLine)",
    url="https://www.kaggle.com/datasets/andyt338/graded-player-props-mlb-nfl-23-sportsbooks", access="Kaggle", license="CC BY 4.0",
    tos_robots="Kaggle ToS", rate_limits="n/a", auth="none", tested_result="OK - parsed", sports=["NFL", "MLB"], adapter="adapters/propline_props.py",
    build_key="propline_props_kaggle",
    fields="event_id, commence_time, market, bookmaker, player_name, outcome_name, line, price_american, resolution, actual_value, closing_price, closing_at, closing_point, opening_price, opening_point, opening_at",
    provenance="per-book props with opening_at/closing_at timestamps", close_trust="verified_pregame_timestamp when closing_at < commence",
    markets=["player_prop"], defects=["14 days only", "DFS pick'em apps + prediction markets excluded (281,475 rows)", "milestone outcomes excluded"],
    verdict_dev="TOO SHORT", verdict_eval="USABLE for a 14-day prop sanity check only")

src(id="kaggle_downloaded_not_adapted", name="Other Kaggle datasets downloaded but not adapted",
    url="christophertreasure/nba-odds-data, christophertreasure/major-league-baseball-vegas-data, erichqiu/nba-odds-and-scores, kirkins/nfl-nba-sportsbook-odds, willvernon/nfl-scores-and-lines, scottfree/sports-lines, michaelmallari/sportsbook-odds-on-nhl-games, jonathanncoletti/nhl-historical-game-data",
    access="Kaggle", license="various", tos_robots="Kaggle ToS", rate_limits="n/a", auth="none",
    tested_result="downloaded; headers inspected; not adapted (duplicates of SBRO/ESPN eras or no book attribution; jonathanncoletti NHL is ESPN-derived)",
    sports=["NBA", "MLB", "NFL", "NHL", "CBB"], provenance="mixed", close_trust="unknown", markets=[], verdict_dev="not assessed in depth", verdict_eval="not assessed")

# ---------------------------------------------------------------- Hugging Face
src(id="minmaxxxer_consensus", name="minmaxxxer odds datasets (Hugging Face)", url="https://huggingface.co/minmaxxxer",
    access="HF resolve/main downloads", license="CC BY 4.0", tos_robots="HF ToS", rate_limits="n/a", auth="none", tested_result="OK - parsed",
    sports=["NFL", "NBA", "NHL", "MLB"], adapter="adapters/minmaxxxer_consensus.py", build_key="minmaxxxer_consensus",
    fields="game_id, date_et, start_time_utc, teams, bookmakers (count), open/close no-vig home win prob, open/close spread_home, open/close total, ATS/total results",
    provenance="median across bookmakers (Flashscore) - CONSENSUS", close_trust="asserted_close_untimed", markets=["spread", "total"],
    defects=["ML only as no-vig probability - skipped", "Cameronkelly92 + Levi1121 HF datasets are byte-identical copies"],
    verdict_dev="USABLE as consensus lines only", verdict_eval="consensus - never DK")

src(id="oddsapiio_closing_sample", name="odds-api-io historical closing odds sample (HF)",
    url="https://huggingface.co/datasets/odds-api-io/historical-closing-odds-sample", access="HF", license="CC BY 4.0 (c) Outlier AS",
    tos_robots="HF ToS", rate_limits="n/a", auth="none", tested_result="OK - parsed", sports=["NBA", "NHL"], adapter="adapters/oddsapiio_sample.py",
    build_key="oddsapiio_closing_sample", raw_files=["hf/odds-api-io/historical-closing-odds-sample/closing_odds.csv"],
    fields="event_id, sport, league, season, kickoff_utc, home/away team, scores, bookmaker, market, line, price_home/draw/away/over/under (decimal)",
    provenance="per-book closing odds (vendor-asserted), no quote timestamps", close_trust="asserted_close_untimed", markets=["spread", "total", "moneyline"],
    defects=["3-way ML skipped", "sample only (2025-12 .. 2026-06)"],
    verdict_dev="SMALL (NBA ~954, NHL ~915 DK games, 2025-26)", verdict_eval="USABLE as independent DK close check for NBA/NHL 2025-26")

src(id="hf_other", name="Other Hugging Face datasets inspected",
    url="oliviersportsdata/*, abetco/odds-history-archive, kennyhyder/sportsbookish-daily-odds, Publicrecords/sports-odds-api-sample, michaelmallari (gated), SmartStake (gated), resfunny717 (3.3 GB), Oronto/baseball-stats-cleaned_oddsportal_mlb",
    access="HF", license="various", tos_robots="HF ToS", rate_limits="n/a", auth="gated ones need login",
    tested_result="oliviersportsdata: ~20-26-row paid samples, full data single-commercial license; abetco: no license, Odds-API-like Oct-Dec 2026 incl. live rows; kennyhyder: Kalshi only; Publicrecords: fake demo data; michaelmallari/SmartStake gated (not requested); resfunny717 no license, skipped; Oronto: OddsPortal MLB ML, no license",
    sports=["various"], provenance="mixed", close_trust="unknown", markets=[], verdict_dev="NOT USABLE", verdict_eval="NOT USABLE")

# ---------------------------------------------------------------- ESPN (reference)
src(id="espn_core_odds", name="ESPN core odds API (reference)", url="https://sports.core.api.espn.com/v2/sports/{sport}/leagues/{league}/events/{id}/competitions/{id}/odds",
    access="public JSON (undocumented)", license="ESPN terms; facts only, raw kept outside repo", tos_robots="robots fetched", rate_limits="self-throttled 1 req/s",
    auth="none", tested_result="OK - CBB cache reused read-only from the other worker; NBA/NHL/NFL/MLB/CFB sample windows fetched by fetch_espn_sample.py",
    sports=["CBB", "NBA", "NHL", "NFL", "MLB", "CFB"], adapter="adapters/espn_core.py", build_key="espn_core_odds_cbb",
    fields="items[].provider{id,name}, details, spread, overUnder, homeTeamOdds/awayTeamOdds {open,close,current}{pointSpread,spreadOdds,moneyLine}, open/close/current total",
    provenance="provider 100 = DraftKings, 58 = ESPN BET (pregame); 200/59 live providers excluded. open/close blocks carry NO timestamps",
    close_trust="asserted_close_untimed", markets=["spread", "total", "moneyline"],
    defects=["some close/open blocks carry a PRICE in the pointSpread/total field (CBB: a decimal price; NFL 2023 provider-58 rows: American prices) - rejected by the line-plausibility guard", "ESPN carried ESPN BET (not DK) for CBB 2024-25"],
    verdict_dev="existing primary source", verdict_eval="reference; holdout 2026-11-10..12-01 excluded from every load")

# ---------------------------------------------------------------- added 2026-12-02 (model-input pass)
src(id="cfbfastr_cfb_line_odds", name="sportsdataverse/cfbfastR-data betting/csv/cfb_line_odds.csv.gz",
    url="https://github.com/sportsdataverse/cfbfastR-data/tree/main/betting", access="gh api contents (one 1.18M-row gz file, updated 2026-06-24)",
    license="No LICENSE file in repo; cfbfastR package docs state CC BY 4.0 for the data repos. Odds originate with the listed books / upstream feed; research inspection only, do not commit raw rows.",
    tos_robots="GitHub public repo; GitHub ToS", rate_limits="n/a (one download)", auth="none",
    tested_result="OK - parsed; 2006-2025 CFB, books incl. DraftKings 2023-2025, ESPN Bet 2023-2025, Bovada 2020-2025, William Hill NJ 2020-2023",
    sports=["CFB"], adapter="adapters/cfbfastr_lines.py", build_key="cfbfastr_cfb_line_odds",
    raw_files=["github/cfbfastR-data/betting/csv/cfb_line_odds.csv.gz (kept under $DATA_SOURCES_ROOT/raw/gh_contents)"],
    fields="id, game_id (ESPN), season, game_desc 'Away@Home', date_time, market_type, abbr, lines, odds, opening_lines, opening_odds, book, season_type, week, home_team_id, away_team_id",
    provenance="One last-listed + optional opening value per game/book/market; no capture timestamps. ESPN Bet last-listed lines matched ESPN core close 100% (51 games, Oct 2025) -> ESPN-derived for that book. DraftKings rows differ from ESPN Bet (spread equal on 37%) so they are a separate feed, but cannot be checked against ESPN (ESPN listed only ESPN Bet pregame in 2023-25).",
    close_trust="archived_final_untimed", markets=["spread", "total", "moneyline"],
    defects=["DK spread/total rows have lines but NO prices (DK moneyline priced)", "'Draft Kings' and 'DraftKings' both present for the same games (de-duplicated)",
             "155,078 rows without game_id; 180,463 rows whose side could not be resolved exactly (mostly pre-2020 abbreviations) - dropped, never guessed",
             "pre-2020 date_time has no timezone", "opening lines on ~10% of rows"],
    verdict_dev="USABLE (research only) for CFB DK lines 2023-2025 (~750-810 games/season) as archived_final_untimed; NOT a verified close",
    verdict_eval="Grading/market-baseline only until a timestamped DK source confirms; ESPN Bet rows usable as ESPN-close proxy")
