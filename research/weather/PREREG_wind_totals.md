# PREREGISTRATION: does the NFL closing total under-adjust for forecast wind?

Status: preregistered before any outcome is joined to any weather value. PAPER / 0u. Measurement only:
no card, ranking, probability, risk cap or frozen artifact changes, and a positive result promotes nothing.
Design accepted by the owner on #57 (`research/weather/DESIGN_weather_sources.md`). Code of record:
`research/weather/wind_totals.py`, frozen in the same commit as this file; tests `test_wind_totals.py`
(synthetic only).

## Question
For outdoor NFL games, is (actual total points − market closing total) related to the wind forecast that was
available before kickoff? If the market fully priced forecast wind, the slope is zero.

## Data
- **Games and market total:** local nflverse `games.csv` (2024 and 2025 seasons, regular season and playoffs).
  The total is nflverse `total_line`, labelled `NFLVERSE_TOTAL_LINE_NOT_DRAFTKINGS`; its book and capture time
  are not verified. No DraftKings history exists before our own captures.
- **Weather:** Open-Meteo Previous Runs API, `<var>_previous_day1` (the forecast made 24 h before the valid
  hour). Label `PROVIDER_ARCHIVED_RUN_UNVERIFIED`: Open-Meteo states the lead time; we cannot prove when it was
  archived. Open-Meteo's own default model blend; units mph, °F, inch; GMT.
- **Point-in-time rule:** N = max(1, ceil((K − P)/24 h)). The reference market is a closing line (P = kickoff),
  so N = 1. Observed weather, reanalysis, the Historical Forecast API, and nflverse's own `temp`/`wind` columns
  (game-day observations) are never used.
- **Venues:** one coordinate per nflverse `stadium_id`, the municipality centroid from Open-Meteo geocoding
  (GeoNames data). Every row starts as `CANDIDATE`; the backfill refuses a venue until the operator marks it
  `CONFIRMED` (contract: `docs/data/OPEN_METEO_RUN_IT_SOURCE.md`). Unconfirmed venues are
  `NO_DATA_VENUE_NOT_CONFIRMED`, never filled.
- **Roof:** nflverse `roof`. Primary sample = `outdoors`. `dome` and `closed` form the placebo. No retractable
  roof is reclassified.
- **Kickoff:** nflverse `gameday` + `gametime`, US Eastern, converted to UTC.

## Variables (fixed)
- Outcome y = home_score + away_score − total_line (overtime points included).
- Primary predictor W = mean of `wind_speed_10m_previous_day1` over the UTC hour containing kickoff and the
  next three hours (4 values). Any missing hour makes the game NO_DATA.
- Gusts (max), precipitation (sum) and temperature (mean) over the same window are recorded for
  **exploratory description only**; they enter no test.

## Split
- 2024: exploratory. Anything may be looked at; nothing from it changes this file's tests.
- 2025: confirmatory holdout. The tests below run once on it.

## Confirmatory test (one per sport; k = 2 reserved)
- k = 2 confirmatory tests are reserved: this NFL test and a future CFB test (needs a CFBD key and its own
  preregistration). α = 0.05 / 2 = 0.025 two-sided for NFL, whether or not the CFB test ever runs.
- Model: OLS y = a + b·W on 2025 outdoor games. Standard error: CR1 cluster-robust, clustered by
  season-week; p-value from t with (clusters − 1) degrees of freedom.
- **Placebo:** the same regression on 2025 dome/closed games, using wind at those venues' coordinates.
  If its p < 0.05, the verdict is `CONFOUNDED_PLACEBO` whatever the primary shows.
- **Coverage:** if more than 10% of eligible 2025 outdoor games lack weather or a total, the verdict is
  `INCONCLUSIVE_COVERAGE`.
- **Verdicts (exact strings):** `WIND_EFFECT_NOT_PRICED_NEGATIVE` (b < 0, p < 0.025),
  `WIND_EFFECT_NOT_PRICED_POSITIVE` (b > 0, p < 0.025), `NO_EVIDENCE_MARKET_UNDERADJUSTS`,
  `CONFOUNDED_PLACEBO`, `INCONCLUSIVE_COVERAGE`.

## Forecast-free baseline (secondary, no decision use)
Fit y = a + b·W on 2024 outdoor games; on 2025 outdoor games report the mean reduction in squared error versus
the 2024 intercept-only (mean bias) prediction. Reported, never used to decide.

## What a result does and does not mean
- A significant negative slope means only that this archived forecast carries information the closing total
  did not fully use, on these seasons. It would justify asking for a go to build a wind-adjusted totals
  challenger, which must then beat both the current model and the market out of sample on its own
  preregistration. It is not a play, not +EV, and not evidence about DraftKings prices.
- A null or placebo failure retires this construction for NFL; it is not re-run with other windows,
  variables or cut-offs.

## Honest limits
- The 2025 outcomes are public and already sit in the same local file. The integrity guard is that this
  file and the code are committed and pushed before `analyze` is run, and the backfill step is given
  game ids, times, venues and roofs only (no scores, no totals).
- The coordinates are town centroids, not stadium points; the forecast grid is coarser than that difference.
- Data budget: one Previous Runs call per venue per season (about 70 calls), far under the free tier's
  10,000/day. Raw JSON stays local, create-only; its SHA-256, byte count, request parameters and capture
  time go into a manifest. Attribution: Weather data by Open-Meteo.com (CC BY 4.0), non-commercial use.
- Open-Meteo's terms cover non-commercial use only; this is personal research. Any commercial use would need
  Open-Meteo commercial access first.

## Run order
1. `python3 research/weather/wind_totals.py candidates --games games.csv --out venues.csv`
2. Operator reviews and marks rows `CONFIRMED`.
3. `backfill --games games.csv --venues venues.csv --raw-dir <local> --out weather.csv --manifest manifest.json`
4. Commit the manifest hashes and per-game weather table (no outcomes).
5. `analyze --games games.csv --weather weather.csv --out result.json`; post the result and verdict on #57.

## Amendment A1 (2026-12-06, before any weather pull and before any outcome join)
- **Venues confirmed** by the operator on #57, comment 7451963369 (posted by bighauss via meta-muse-ai,
  not edited), for the file at commit 6bb506f0 (git blob 8e756a0f…; sha256 3ecc54d3…). All 34 rows CONFIRMED.
  Copied unchanged except `status` to `venues_nfl_confirmed.csv`; the candidate file is not edited.
- **Neutral-site games are excluded from every sample** (`location == "Neutral"` in nflverse). Reason, found
  while checking the operator's Berlin/Dublin/Madrid flags: the local file keys 2025's international games to
  the home team's own stadium (Dublin → PIT00, Madrid → MIA00, Berlin → IND00 closed, São Paulo → LAX01 dome,
  London → CLE00 / NYC01 / JAX00). Their coordinates and roof would be wrong, and the São Paulo and Berlin
  games would land in the placebo. One rule for both seasons: 7 games in 2024, 8 in 2025 (international games
  plus the neutral-site playoff/Super Bowl games). Excluded games are not counted as missing.
- Decided from venue fields only; no score, total or weather value was read. Variables, split, α, placebo,
  coverage gate and verdicts are unchanged.
