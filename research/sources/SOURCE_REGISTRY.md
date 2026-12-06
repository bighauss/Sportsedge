# Source registry (decisions of record, PAPER / 0u)

One row per external source the owner has ruled on. Status meanings:
- **APPROVED**: may be ingested under the stated limits.
- **APPROVED_DESIGN**: terms read; may be used once its design is accepted.
- **MANUAL_REFERENCE_ONLY**: a person may look; no automated collection.
- **PERMISSION_REQUIRED**: needs the provider's written permission.
- **LICENSE_CANDIDATE**: paid, not purchased.
- **NOT_PERMITTED**: the provider's terms bar our use.

Raw provider bytes stay local; only hashes and aggregates are committed.

| Source | Status | Basis (date read) | Limits / notes |
|---|---|---|---|
| DraftKings | APPROVED (rendered pages only) | owner rule | Never the DK API. Captures by the capture owner, hashed at capture. |
| PropLine | APPROVED | CC BY 4.0 | Attribution. |
| Kalshi API | **NOT_PERMITTED** | Developer Agreement v1.1, read in full by the capture owner (#57 c7451547026, 2026-12-06) | §3: use limited to a member's own trading, all other uses disallowed. §3.1: no collecting, caching, aggregating or storing; sharing needs prior written authorization. §3.5: no benchmarking. §4.1: members only. One test call (series list) was made before the agreement was found; its output was deleted unused. Hosts removed from the allowlist. The only way back is written authorization from Kalshi, requested by the owner. |
| BestBook API | LICENSE_CANDIDATE | terms read 2026-12-05 | Paid ($22/month), not purchased. Own-research use only; no redistribution. Not DK evidence of record. |
| Covers | MANUAL_REFERENCE_ONLY | owner ruling 2026-12-05 | No scraping, no hidden endpoints. |
| ScoresAndOdds | PERMISSION_REQUIRED | owner ruling 2026-12-05 (terms bar scraping) | Not on the allowlist. |
| Kaggle | NOT_APPROVED | login wall | — |
| Open-Meteo Previous Runs API | APPROVED_DESIGN | open-meteo.com/en/terms and /en/licence, read 2026-12-06 | Free tier: non-commercial only ("Private or non-profit websites or apps that do not have subscriptions or advertising"), under 10,000 calls/day, 5,000/hour, 600/minute. CC BY 4.0: "Weather data by Open-Meteo.com". Keyless 200 confirmed with one call. The pricing FAQ says historical APIs need the Professional plan on *paid* tiers; free-tier coverage of Previous Runs is inferred from that working call, not stated. Any commercial turn needs a paid plan. Design: `research/weather/DESIGN_weather_sources.md`. |
| Open-Meteo Historical Forecast API | NOT_FOR_FEATURES | docs: "Each run's first few hours are stitched into a continuous hourly timeseries" | Short-lead forecasts, nearly observed weather; hindsight for any pre-game prediction. Not used as a model input. |
| NWS api.weather.gov | APPROVED_DESIGN | weather.gov/documentation/services-web-api and /disclaimer, read 2026-12-06 | "Open data, free to use for any purpose"; public domain. Do not imply NOAA endorsement. User-Agent header required. Current forecasts only (alerts: past 7 days): prospective capture only, no backfill. |
