# DESIGN (not a preregistration): point-in-time weather for NFL / CFB / PGA

Status: **owner decisions 2026-12-06 (#57):** NFL wind-on-total adjustment RETIRED (failed its one-shot 2025
holdout, `research/weather/data_nfl/result_nfl.json`); live weather capture RETAINED as a lightweight research
input for future testing only (no model input, no card use). QB/kicking weather sensitivity and CFB weather
validation: not started, no go given. Locked NFL model: unchanged.

Original status: design for owner review. Sources approved #57 (Open-Meteo, NWS). PAPER / 0u. No model logic, card, ranking or
frozen artifact changes. Terms and statuses: `research/sources/SOURCE_REGISTRY.md`.

## The point-in-time rule
A weather input is admissible for a prediction made at time P for a game starting at K only if it was issued before
P. Observed weather, reanalysis and Open-Meteo's Historical Forecast API (stitched first hours of each run) all fail
this rule and are never model inputs.

## 1. Backtests: Open-Meteo Previous Runs API
- `<var>_previous_dayN` is the value for the valid hour forecast N x 24 h earlier (N = 1..7, provider's definition).
- Choose N = max(1, ceil((K - P) / 24 h)). The chosen forecast was then issued at or before P. This is conservative: it may be older than what was available, never newer.
- Variables at the kickoff hour and the next 3 hours: `wind_speed_10m`, `wind_gusts_10m`, `precipitation`, `temperature_2m`.
- Coverage: most models from January 2024, so backtests cover the 2024 and 2025 seasons only. Earlier games are NO_DATA, never filled from observed weather.
- Label every value PROVIDER_ARCHIVED_RUN_UNVERIFIED. Open-Meteo states the lead time; we cannot independently prove when it was archived.
- Venue coordinates and roof status come from the existing operator-supplied contract (`docs/data/OPEN_METEO_RUN_IT_SOURCE.md`). Domes and closed roofs get no weather; an unconfirmed retractable roof is UNKNOWN.
- Raw JSON stays local; its SHA-256 and the request parameters are recorded. Budget: one call per venue-season-range, well under 10,000/day.

## 2. Going forward: Open-Meteo forecast + NWS, captured together
- At each NFL / CFB capture wave, for outdoor venues only: one Open-Meteo forecast call (existing `open_meteo_pit.py`) and one NWS call (`/points/{lat},{lon}` then `forecastHourly`).
- Both raw responses go to local files; hashes go into the hourly receipts. NWS gets a generic User-Agent with no personal or project details.
- Output: the two providers' kickoff-hour wind, gust, precipitation and temperature, plus their disagreement. When the providers disagree by more than a fixed threshold (set in the preregistration), the input is flagged, not averaged silently.

## 3. PGA
Morning/afternoon wave weather needs tee times from an approved source, and none exists (DataGolf is paid; PGA Tour
and OWGR sites have no documented public API). Tee times are NO_DATA; PGA weather waits for a permitted tee-time source.

## First use, after the owner accepts this design: measurement only
Question: does DraftKings' total under-adjust for forecast wind? On 2024-25 outdoor NFL and CFB games, regress
(actual total - market total) on pre-kickoff forecast wind and gusts. Settled details, fixed in the preregistration
before outcomes are joined:
- **Market reference:** the nflverse / CFBD closing total, labelled NOT DraftKings. No DK history exists before our captures.
- **Data split:** 2024 trains, 2025 is held out.
- **Errors:** clustered by game week.
- **Controls:** a dome/closed-roof placebo, and a forecast-free baseline.

A significant result would justify building a wind-adjusted totals challenger. That challenger needs its own go and
must beat both the current model and the market out of sample. Nothing here touches a card.
