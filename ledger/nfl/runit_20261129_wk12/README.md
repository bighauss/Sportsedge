# NFL RUN IT pregame record — Sun Nov 29 2026, Week 12 (PAPER / 0u / NON_COUNTED)

Saved before the 12:00 PM CT kickoffs, for grading against final scores and box scores.

- Runner: `models/nfl/runit_nfl.py` @ PR #600 head 8868fdb (RUNIT_NFL_20261129_R2, pricing R2_KEYWEIGHTED, card model weight 0.0)
- Projection: R2 (`--history`), fit on 2023-2026 completed games from `research/chatgpt-nfl-history-20261129` @ a01e896 (`nfl/research/data/nflverse_games_2022_2026_asof_20261129.csv`, local sha256 7673da06...3506), as-of 2026-11-29T14:00Z
- Board: DraftKings screenshots 7:41-7:43 AM CT. 11 games (incl. CAR@TB Mon), full + 1H lines, 370 props (pass/rec/rush yds, receptions, pass TDs, rush+rec). TD scorer markets not priced (one-sided).
- Slate inputs: QB change = MIN, BAL, MIA, NE, LAC, SEA, SF, ARI, LV (LV assumed). Rest from the last game in history. CIN 45F, CLE 43F; wind not captured.
- Local artifact hashes: ledger.jsonl 2b60872b...15ac (502 rows), manifest.json 35f82e23...0e55, board_r2.json e607bc33...73506

## Projections (away-home)
ATL@MIN 21.9-17.3 | NO@CIN 21.9-27.7 | TEN@JAX 18.1-30.0 | NYG@IND 23.0-23.4 | BAL@HOU 18.1-27.8 | NYJ@MIA 22.2-20.3 | NE@LAC 25.3-15.6 | SEA@SF 24.7-19.0 | WAS@ARI 25.0-20.3 | LV@CLE 17.6-28.7 | CAR@TB 21.9-25.4

## Results
Validated card: 0 plays. Policy holds: 51 (GAP_HOLD_GT_12PP), 6 (NFL_GAP_HOLD_GT_6PTS).

`pregame_record.csv`: all 132 game-line rows + 179 prop rows with EV >= 2% or held. Not listed: 191 props (146 filtered as contradicting the projection, 43 negative EV, 2 under 2%). Every listed row keeps the probabilities and status it had at run time.

Status codes: ok = qualified, filt = contradicts projection, neg = negative EV, nonpos_blend = blended EV <= 0, lt2 = EV < 2%, ev_gt25 = EV > 25% outlier hold, dedup = same-signal duplicate, hold = policy hold. After `|`: the policy holds that fired.

Caveats: props scale off the projected total, so they aren't independent of the game projection. The QB effect is a generic starter-change coefficient. R2 doesn't beat the closing market in backtest.
