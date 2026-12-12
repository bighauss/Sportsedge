# CBB travel / rest challenger: KILLED at the design screen (2026-12-12). PAPER / 0u

**Verdict: KILLED.** No forward window was opened: a full prior season shows no travel or rest signal beyond a pregame efficiency projection, so a forward test would spend its window on a null. Recorded in the coverage inventory as `NO_MODEL (travel: tested, killed)`.

## What was tested
- **Data:**
  - ESPN scoreboards for 2025–26 (156 days, 6,300 completed D1 games): venue city/state, neutral flag, team IDs, finals.
  - Venues geocoded with Open-Meteo for lat/lon, elevation and time zone: 340 of 346 places. Five foreign venues and Riverdale NY are `NO_DATA`.
  - Each team's home is the city of most of its own non-neutral home games.
- **Baseline:** Torvik `2026_super_sked.csv` **pregame** projection (column 54, not the hindsight recompute in column 4).
  - Joined on date plus the exact final-score pair: 5,855 of 6,300 games. 434 same-day score-pair collisions were dropped; that is random with respect to travel.
  - Residual mean −0.01, SD 12.70: home court is already in the baseline.
- **Features** (`travel_features.py`, point-in-time, tested): each team's trip miles from its previous venue (or home), time zones crossed, altitude climbed over home, and days of rest capped at 7.
- **Fit:** OLS of the home-margin residual on home-minus-away differences.
  - Trained on games before 2026-02-01 (3,240); tested on Feb 1 onwards (1,842 with complete features).

## Results

| feature | coef (pts) | se | t |
|---|---|---|---|
| trip miles diff (per 1,000 mi) | −0.33 | 0.58 | −0.57 |
| abs time-zone diff | +0.02 | 0.45 | +0.05 |
| altitude climb diff (per 1,000 m) | +0.04 | 0.72 | +0.05 |
| rest diff (cap 7) | +0.06 | 0.14 | +0.45 |

- **Out-of-sample MSE:** 125.92 baseline vs 126.07 with travel, so travel makes predictions slightly **worse**. Dropping any single feature also fails to beat the baseline.
- **Extremes** (non-neutral, mean home residual ± se):

  | Cut | n | Mean residual |
  |---|---|---|
  | visitor climbs ≥1,000 m | 142 | +1.32 ± 0.99 |
  | visitor trip ≥1,500 mi | 197 | −0.11 ± 0.87 |
  | ≥2 time zones | 253 | +0.03 ± 0.78 |
  | west→east ≥2 tz | 117 | +0.85 ± 1.16 |
  | visitor 1 day of rest vs home ≥3 | 121 | +1.05 ± 1.15 |

  None is distinguishable from zero across seven cuts.
- **Rest:** consistent with the scout lane's earlier failed rest-differential replication (reported by Rocky; that artifact is not in the repo, so **unverified** here).
- **Altitude:** at +1.3 ± 1.0 it is the only cut above 1 SE. It is noted, not pursued; reopening it needs a new registration with an untested season.

## Reproduce
Run from a scratch directory. Raw ESPN/Torvik bytes are not committed.
1. Fetch the ESPN scoreboards for 2025-11-03..2026-04-07 (`groups=50`) into `sb/`, and `barttorvik.com/2026_super_sked.csv`.
2. `python parse_espn.py sb espn_2026.json`
3. `python geocode.py espn_2026.json places.json`, re-running for any HTTP failures.
4. `python join_torvik.py super_sked_2026.csv espn_2026.json joined.json`
5. `python fit.py <this folder>` (needs numpy).
