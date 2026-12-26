# NFL QB source audit: nflverse listed starter vs ESPN box score (2026 REG weeks 1–15)

Date: 2026-12-21. PAPER / 0u. No model or pricing change.

## Why
On 2026-12-20 nflverse `games.csv` listed Trevor Lawrence (JAX) and Kyle McCord (MIA) as starters. ESPN news, and later the box scores, showed that Quinn Ewers and Malik Willis started. The runner's `qb_new` fill reads those listed starters. That run was corrected only by a manual board override.

## Sources
- nflverse `games.csv` from raw.githubusercontent.com/nflverse/nfldata, sha256 f9ac550cb1fc872a…, captured 2026-12-21.
- ESPN `site.api.espn.com` scoreboards (2026, seasontype 2, weeks 1–16) and 223 STATUS_FINAL game summaries.
  - Combined sha256 of the sorted summaries: 718ccdaec84bde1b….
  - Captured 2026-12-21T17:01:27Z.
- The ESPN starter proxy is the first-listed passer. That passer also had the most attempts in every mismatch below.

## Result
- 446 team-games compared; all games joined.
- 27 raw name mismatches. 3 are only "Anthony Richardson" vs "Anthony Richardson Sr.", so **24 real mismatches (5.4%)**.
- Mismatches appear in 13 of 15 weeks.
- The listed QB differs from the actual passer even after the game, so nflverse has not back-corrected 2026.
- Examples:
  - SEA Lock/Darnold, weeks 1, 3–6 and 10.
  - WAS Daniels/Mariota, weeks 3 and 13.
  - NE Maye/DeVito, weeks 10 and 12.
  - BAL Jackson/Fagnano, week 8.
  - JAX and MIA, week 15.

## Effect
- **Live runs:** a stale listed QB sets `qb_new` wrong for that game. R2 fits QB-change coefficients, so a wrong flag mis-projects the margin and total.
- **History:** the walk-forward fits use the same listed IDs, so 2026 training flags hold this noise and the coefficients likely shrink toward 0.
- The size of the history effect was **not measured**. ESPN gives names, not nflverse GSIS IDs, so substituting them would need an ID map.

## Change
`models/nfl/qb_check.py` is a pre-run warning tool and changes no pricing.
- It compares the nflverse listed QB and the 8-game modal starter with ESPN's depth chart: the first QB not marked Out, Doubtful, IR or Suspension.
- It prints `LISTED_QB_DISAGREES`, `QB_NEW_DISAGREES`, `QUESTIONABLE`, `NO_CHART` or `NO_NFLVERSE_ROW`.
- The operator sets `away_qb_new`/`home_qb_new` on the board, and board values already win.

On the Dec 20 slate, with depth charts fetched the next day (not point-in-time), it flags JAX and MIA as stale. It also marks the ARI QB as QUESTIONABLE; ARI's actual starter was Carson Beck.
