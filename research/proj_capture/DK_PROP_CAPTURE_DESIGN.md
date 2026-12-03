# DRAFT — forward DraftKings prop + line capture via The Odds API (NOT ENABLED)

Status: **design only. Nothing here runs.** No workflow file is added and no API call has been made. Enabling it
needs the owner's explicit OK on quota use of the `ODDS_API_KEY` Actions secret (the plan size behind that key is
unknown to us; `x-requests-remaining` will tell on the first call).
PAPER / 0u / NON_COUNTED. Captures are DraftKings rows only, labelled DraftKings; consensus is never relabelled.

## Why
No free, licensed history of DraftKings player-prop lines exists beyond PropLine's 14 days (Sep 15-29 2026). K1/HB1
(MLB) and NP1 (NFL) can only be tested against the market on forward, timestamped captures. CFB has no free
timestamped game lines at all (only one 68-game sample week).

## Cost rules (The Odds API v4 docs, read Dec 2 2026)
- `GET /v4/sports/{sport}/events`: free. Used to list event ids and commence times.
- `GET /v4/sports/{sport}/odds` (featured h2h/spreads/totals, ALL events in one call): cost = markets x regions.
- `GET /v4/sports/{sport}/events/{id}/odds` (props): cost = unique markets RETURNED x regions; `bookmakers=draftkings`
  (up to 10 books) counts as 1 region.
- Plans (site, Dec 2 2026): free 500/mo; 20K $30/mo; 100K $59/mo; 5M $119/mo; 15M $249/mo.

## Capture schedule (per event): two snapshots, T-90 min and T-10 min before commence (closing proxy)
| Sport | Endpoint | Markets (DK) | Credits / event / snapshot | Events / season | Season credits (2 snaps) |
|---|---|---|---|---|---|
| MLB | event odds | pitcher_strikeouts, pitcher_outs, batter_hits, batter_total_bases | 4 | 2,430 | **19,440** |
| NFL | event odds | player_pass_yds, player_rush_yds, player_reception_yds, player_receptions, player_anytime_td | 5 | 285 | **2,850** |
| CFB | event odds | same 5 as NFL (DK lists props mainly for larger games; assume 50 events/week x 15 weeks) | 5 | ~750 | **~7,500** |
| CBB | event odds | player_points, player_rebounds, player_assists, player_threes (assume 30 events/day x ~130 days) | 4 | ~3,900 | **~31,200** |
| CFB | featured odds | h2h, spreads, totals for all games, 4 calls per Saturday + 2 midweek | 3 per call | 6 calls/week x 15 | **270** |
| CBB | featured odds | h2h, spreads, totals, 2 calls per game day | 3 per call | ~260 calls | **~780** |

Worst-case monthly peaks: CBB props Jan-Feb ~7,200/mo + CFB Oct-Nov ~2,100/mo + NFL ~950/mo. MLB in season ~3,300/mo.
-> Everything fits the **20K/month plan**; the free 500/mo tier fits only MLB pitcher Ks at one snapshot
(1 market x ~15 games/day x 30 days = ~450/mo) or NFL props at one snapshot (~5 x 16 x 4.3 = ~350/mo).
Cheapest useful start (fits 500/mo free tier): MLB `pitcher_strikeouts` only, T-10 snapshot (~450/mo), which is exactly
what K1's market test needs. MLB is off-season now (next: late March 2027); NFL/CFB/CBB are in season now.

## Storage and provenance (same rules as existing captures)
- Raw response bytes + sha256 + `captured_utc` + `x-requests-used/remaining` headers -> private artifact (Actions
  artifact, 90-day retention) or `--private-dir`; NEVER committed raw (The Odds API terms).
- Normalized row: sport, event_id, commence_utc, book=draftkings, market, player, side, line, price, book
  `last_update`, captured_utc. A row counts as pregame only if captured_utc < commence_utc (parsed datetimes).
- Join to MLBAM / nflverse / CFBD / ESPN ids by exact normalized name + team; unmatched rows are counted, not guessed.

## Draft workflow (NOT committed as a .yml; would live at .github/workflows/dk-prop-capture.yml once approved)
```yaml
name: DK prop capture (PAPER, owner-approved quota only)
on:
  schedule: [{cron: "*/10 15-23 * * *"}, {cron: "*/10 0-4 * * *"}]   # every 10 min, 9am-11pm CT
  workflow_dispatch: {}
permissions: {contents: read}
jobs:
  capture:
    if: vars.DK_PROP_CAPTURE_ENABLED == 'true'          # owner flips this repo variable to enable
    runs-on: ubuntu-latest
    timeout-minutes: 8
    steps:
      - uses: actions/checkout@v4
        with: {persist-credentials: false}
      - uses: actions/setup-python@v5
        with: {python-version: '3.12'}
      - name: Capture events in the T-90 / T-10 windows only (hard monthly credit cap)
        env: {ODDS_API_KEY: "${{ secrets.ODDS_API_KEY }}", MONTHLY_CREDIT_CAP: "18000"}
        run: python -m research.proj_capture.dk_prop_capture --sports mlb,nfl,ncaaf,ncaab --windows 90,10 --out capture_out
      - uses: actions/upload-artifact@v4
        with: {name: dk-prop-capture-${{ github.run_id }}, path: capture_out, retention-days: 90}
```
Guards the capture script must have before enabling: stop when `x-requests-remaining` < reserve; never call the
event-odds endpoint outside the two windows; refuse if the monthly cap would be exceeded; never print the key.

## Owner decisions needed
1. Approve quota use of `ODDS_API_KEY` (and say which plan it is on), or approve the free-tier start (MLB Ks only).
2. Which sports first (recommendation: NFL + CFB props now, they are in season; MLB Ks from March 2027).
