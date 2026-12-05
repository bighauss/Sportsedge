# Which free inputs could add information versus the DraftKings market

PAPER / 0u / NON_COUNTED. **Nothing below is backtested.** So far our independent
ratings have **not** beaten DK closing lines (CBB calibration audit, earlier PGA and
NFL work). Box-score ratings are things the market already prices well. The ranking
below favours inputs that are:

1. **Timestamped**, so we know when the information appeared.
2. **Late-breaking or structural**, the kind the market may under-adjust for.
3. **Free of leakage** after the filters in `adapters/`.

Every item is a hypothesis to test chronologically against DK close (or the best DK
proxy in `research/odds_sources`) before it is used for anything.

## Cross-sport rules
- Never use a column that is post-game, end-of-season, or captured after the start.
  The adapters drop or flag these; `reports/coverage.md` shows what is left.
- An injury source with no timestamp, such as nflverse injuries, is weaker than a
  timestamped one, such as the official NBA report or ESPN injury snapshots. Start
  capturing the forward-only sources daily now (ESPN injuries, NHL snapshots, MLB
  probables). Their value grows with history.
- The odds labels come from `research/odds_sources` trust classes. Never treat an
  untimed archive as a verified close.

## PGA
1. **Pre-event form from ESPN hole scores.** Use `golfastr.prior_rounds`: field-relative
   strokes over the last N rounds, using only events before the current one. It covers
   2004-2026. It is the base input, not an edge in itself.
2. **Course and hole-type fit from hole-by-hole history.** Use par-3/4/5 scoring and
   the variance of a player's past rounds at the same venue. Hero/Albany history is in
   `/workspace/pga_hero_grok` and is handled by the PGA worker (not duplicated here).
3. **Round-1 / first-round-leader research.** `golfastr.first_round_table` gives R1
   to-par and rank for grading FRL and R1 matchup markets. The R1 tee-wave split needs
   tee times, which are ShotLink data and therefore **excluded**. Use the wave only if
   an ESPN-sourced tee time can be captured forward.
- Excluded: golfastr shots, tee_times, course_setup, strokes_gained, and the
  win_prob/wpa columns (pgatour.com-derived). DataGolf is paid.

## CBB
1. **Rotation and minutes continuity, plus who-played, from hoopR player_box.** Use
   prior games only. Missing starters are a known market input, but the market is
   slower in low-profile conferences. This is the most plausible source of edge, and
   it is still unproven.
2. **Schedule spots from the hoopR schedule.** Rest days, travel distance (venue
   city/state), neutral site, and back-to-back road games.
3. Tempo and efficiency from team_box with `prior_rolling`. The market prices this
   heavily, so expect little.
- No free timestamped CBB injury feed exists. The ESPN endpoint returned 0 rows.
- Torvik is excluded (blocked upstream, end-of-season leakage).
- The CBBD key needs a signup.
- The spent holdout (2026-11-10..12-01) is dropped at load.

## NFL
1. **Depth-chart changes before kickoff.** nflverse depth_charts has 221 timestamped
   pulls in 2025. QB, OL and CB changes are the high-information events.
2. **Final injury designations** (nflverse injuries), assumed available at kickoff.
   Verify them against forward ESPN injury snapshots. Questionable-tagged starters are
   where pricing errors would be.
3. Referee crew tendencies (officials 2015+), using prior seasons only, for totals and
   penalties. Coach, rest, roof and surface come from schedules.
4. Prior-game EPA, success rate and PROE from pbp and FTN charting. These are well
   priced.
- Drop schedule temp/wind, because they are game-time observations. Use forecasts
  captured forward if a robots-permitted source exists; NWS and Open-Meteo robots
  currently disallow access.

## CFB
1. **Transfer-portal net talent** (sdv cfb_team_portal, 2015-2026) as an early-season
   prior. The market's early-season numbers lean on last year. Timing is undocumented,
   so use it for preseason and weeks 1-4 only.
2. **Market baseline.** cfbfastR now gives DK lines for 2023-2025 (about 750-810 games
   per season). They are untimed archives (`archived_final_untimed`), and the DK
   spread/total rows have no prices. The ESPN Bet rows match the ESPN close exactly.
3. Prior-game PBP efficiency (sdv cfbfastR pbp, 2014+). Not built yet.
- CFBD (returning production, talent, SP+) needs a key signup.

## MLB
1. **Probable starters and lineups captured pregame** (statsapi, forward only), joined
   to prior-start Statcast pitch quality (sdv mlb_statcast). Starter changes after
   lines open are the classic under-adjusted input. Historical probables equal the
   actual starters, so for history they are **grading only**.
2. **Park × wind direction.** Combine park azimuth and elevation (sdv mlb_parks) with
   forecast wind for totals. This needs a robots-permitted forecast source (blocker).
   Meteostat observations are non-commercial and leak mildly.
3. Bullpen fatigue: pitches thrown over the previous 1-3 days, from Statcast.
- The statsapi terms are non-commercial. The owner must confirm the research use.

## NBA (if time)
1. **Official injury report timing** (sdv nba_stats_injury_report, 2019-2026,
   timestamped). Use status changes in the last report before tip. This is the
   cleanest as-of injury source found, but the market reacts within minutes. Test it
   only against a timestamped DK close.

## NHL (if time)
1. **Confirmed or probable goalie before puck drop** (sdv nhl_pregame_snapshots,
   timestamped). It exists only from 2026-11-25, so it is forward or paper only, and
   26% of rows are post-start and dropped.
2. Back-to-backs and travel from the api-web schedule.

## Owner blockers
- Free keys that need a signup: CBBD/CFBD, and a Kaggle account plus token.
- Paid: DataGolf.
- Barred: pgatour.com (owner rule).
- Robots disallow: Open-Meteo, NWS api.weather.gov, NCEI `/data*`.
- barttorvik blocks automated access.
- Non-commercial terms to confirm: the MLB Stats API and Meteostat data.
