# CFB bowl season (Dec 12, 2026). PAPER / 0u. Validated edges: 0

## Market test (`bowl_hunt.py`; protocol in the file, discovery committed before the holdout)

The sample is FBS postseason games, 2006–2025: closing lines from cfbfastR-data (Pinnacle first, then DraftKings, ESPN Bet, Bovada, consensus) joined to ESPN finals.
- 568 games were joined.
- 38 were dropped for the owner pricing exclusions.
- 33 had no resolvable line.

Ten bowl-only bet cells were tested at an assumed −110 (breakeven 52.38%):

| cell | discovery 2006–15 | holdout 2016–25 |
|---|---|---|
| underdog ATS | 50.5% (n 218) | 49.9% (n 339) |
| favourite ATS | 49.5% | 50.1% |
| dog +7 or more | 49.3% (75) | 50.4% (137) |
| dog under 7 | 51.0% (143) | 49.5% (202) |
| over | 52.7% (222) | 50.9% (342) |
| under | 47.3% | 49.1% |
| under, total ≥ 60 | 44.3% (79) | 53.5% (86) |
| under, total < 50 | 43.5% (62) | 38.4% (99) |

**0 of 10 survive discovery**, and the holdout has nothing to confirm. Bowl closing lines are efficient against simple side and total rules. Coverage caveats:
- 2006–2010 have about 13 joined bowls a season;
- 2018 has none (no line rows resolved).

## Pipeline repairs (`models/cfb/cfb_run_it.py`; the frozen model is unchanged, sha pin passes)

1. **Bowls were invisible.** The runner fetched CFBD `seasonType=regular` only, so every bowl and CFP line was unmatched.
   - New opt-in flag `--include-postseason` also fetches `seasonType=postseason`.
   - The default is unchanged, because the CFBD seasonType hold still stands for regular-season runs.
2. **The prior was reapplied in bowls.** CFBD numbers postseason games week 1. The frozen model fades its talent/returning prior by week 6, so a bowl would have used 83% of the preseason prior.
   - Postseason games are passed as last regular week + 1 (prior fully faded).
   - CFBD's own week is kept as `cfbd_week`.
3. **Opt-outs.** No free CFB injury feed exists. `--include-postseason` now refuses to run without `--injuries`; list opt-outs there as status OUT, with `teams_reviewed`.

Tests: `models/cfb/test_cfb_bowl_postseason.py` (5).

## Still blocking a CFB card
- `CFBD_API_KEY` is not set in this environment, so the runner exits before any request (fail-closed).
- The incumbent model has no evidence of beating the market:
  - segment hunt: 0 survivors;
  - key-number arms: no gain over the incumbent, which doesn't beat the market either;
  - this bowl test: no edge.

Any card it prints is unvalidated, PAPER / 0u.
