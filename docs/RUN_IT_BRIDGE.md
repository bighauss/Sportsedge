# RUN IT bridge — how ChatGPT runs SportsEdge

ChatGPT cannot dispatch workflows or push to main. It **can** post issue comments,
so a comment is the request and a reply comment is the result.

## Request (ChatGPT does this when the owner says RUN IT)
1. Get odds: read the owner's screenshots/PDFs, or Muse's capture if the owner pointed to one.
2. Transcribe every DK row exactly. Unreadable price → leave the row out and say so; never guess.
3. Post ONE comment on queue issue **#583** (only that issue is read):

````
RUN IT CBB
```sportsedge-run-it
{"schema": "sportsedge-run-it-v1",
 "request_id": "cbb-2026-11-28-a",
 "sport": "CBB",
 "capture_source": "screenshot",
 "captured_utc": "2026-11-28T17:05:00Z",
 "board_csv": "sport,away,home,market,line,price_a,price_b,period,player,dk_event_id,tip_utc,captured_utc,source,note\n\"CBB\",\"Saint Bonaventure\",\"Belmont\",\"SPREAD\",\"4.5\",\"-110\",\"-110\",\"FG\",\"\",\"35083406\",\"2026-11-28T23:00:00Z\",\"2026-11-28T17:05:00Z\",\"screenshot\",\"\""}
```
````

- `request_id`: lowercase letters/digits/dashes, 3–64 chars, **new for every request**.
- `sport`: `CBB`, `CFB` or `NFL`.
- `capture_source`: `screenshot`, `pdf` or `muse`.
- Side order is part of the contract: SPREAD/ALT_SPREAD/ML `price_a` = away, `price_b` = home;
  TOTAL/ALT_TOTAL/TT_HOME/TT_AWAY/BOTH_TEAM_TOTAL `price_a` = **Over**, `price_b` = Under;
  `PLAYER_*_AT_LEAST` `price_a` = yes, `price_b` blank. The bridge passes `--totals-order-verified` on that basis.
  `normalize_cbb` then emits the runner contract before the card is built: SPREAD/ALT_SPREAD/ML
  `price_a` = home, `price_b` = away, and the spread line is the home line. Totals are unchanged.
- CBB `board_csv`: header exactly as above (same format as `models/cbb/lines/*.csv`).
  Over 50 KB → split into parts: add `"part": 1, "parts": 3` …, header only in part 1,
  same `request_id`/`captured_utc` in every part, one comment per part.
- CFB: use `"lines_json"` (same shape as `models/cfb/lines/2026-11-21_dk.json`), single part.
  **Every game needs `kickoff_utc`** (`YYYY-MM-DDTHH:MM:SSZ`): convert the screenshot's CT time using the
  slate date. A bare `"11:00 AM"` is refused because it can't prove the game hasn't started. `kickoff_ct`
  is optional and, if given, must match. Each market needs its line and both prices.
  Props (`pass_yds`, `rush_yds`, `rec_yds`) need away/home matching an accepted game, a player name,
  the player's team as `teamAbbr` (e.g. `"BYU"`; same-name players on both teams stay separate),
  a numeric `line` and a numeric `overOdds`; anything else is excluded with a reason, the rest still runs.
  Props without a readable team are excluded (`PROP_TEAM_IDENTITY`) rather than guessed.
- CBB milestone props: only the families the runner prices (`PLAYER_POINTS/REBOUNDS/ASSISTS/THREES/
  PRA/PR/PA_AT_LEAST`). `SPREAD`/`TOTAL`/`ML` hold ONE main line per event: a newer capture of a moved
  line replaces the old line; `ALT_*`, `TT_*` and milestones are ladders and keep every line.
  One `dk_event_id` must always carry the same away/home/tip, or every row of that event is excluded.
- NFL: instead of `board_csv`, send `"week": 14`, optional `"hold_teams": "NO,MIA"` (teams with an
  unmodelled QB change; their sides are withheld), `"games_csv"` (required) and optional `"props_csv"`:
  - `games_csv` header `home,away,market,period,side,line,price_a,price_b` (D2 board format: spread row
    `side=home` with the home line, `price_a`=home; total `side=home`, `price_a`=Over; moneyline `price_a`=home;
    `period` `FG` or `1H`; team codes like `DET`).
    Every row needs exactly as many cells as the header, including empty trailing ones, or it is excluded
    as `NFL_ROW_WIDTH`. A moneyline's `line` and a total's `side` are ignored.
  - `props_csv` header `player,team,market,line,price_over,price_under` (U1 format; markets like `pass yds`,
    `rec yds`, `receptions`, `rush yds`, `rush+rec yds`, `pass tds`, `pass attempts`, `pass completions`,
    `anytime td`; blank `price_under` = one-sided).
  - **Easiest:** `python tools/nfl_muse_to_bridge.py --capture CAP.csv --inactives INACT.csv --captured-utc T
    --week 14 --hold-teams NO,MIA --request-id nfl-YYYY-MM-DD-x --out-dir DIR` writes ready comments
    `DIR/request_part_N.md` covering every captured market (spreads, totals, ML, team totals, alt lines, props)
    and the inactive list; it prints counts and skip reasons only. Post each part as its own comment.
    Started games are refused at run time against the nflverse schedule (GAME_STARTED, PROP_GAME_STARTED;
    games not on the schedule: GAME_NOT_ON_SCHEDULE; nothing left: BLOCK_NFL_ALL_GAMES_STARTED).
  - By hand from a Muse capture CSV: map `Passing Yards`→`pass yds`, `Receiving Yards`→`rec yds`, `Rushing Yards`→`rush yds`,
    `Rush + Rec Yards`→`rush+rec yds`, `Passing TDs`→`pass tds`, `Pass Attempts`→`pass attempts`,
    `Completions`→`pass completions`, `Anytime TD`→`anytime td`; `over_price/under_price`→`price_over/price_under`.
    Pass the official inactive list as `"inactive_players": ["Chris Godwin Jr.|TB", ...]` (part 1); their
    props are excluded as `PROP_PLAYER_INACTIVE`, matching names regardless of Jr./III/punctuation.
    U1 does not redistribute an inactive player's workload, so when an inactive player had a prop in the
    request, his teammates' receiving/passing props are held as `PROP_TEAMMATE_OF_INACTIVE_HELD`.
  - Over 50 KB → parts (`"part"`/`"parts"`); each part may carry `games_csv` and/or `props_csv`; part 1 must
    carry `games_csv`; a repeated header line in later parts is dropped.
  - Runs the unmodified D2 drive sim (5,000 sims), U1 usage props and the experimental card renderer on the
    nflverse warehouse (cached between runs, refreshed for the current season each run). Card = experimental,
    unvalidated, PAPER 0u; EV > 20% or model-vs-DK gap > 0.12 is disagreement, not edge.
- RUN IT ALL = one request per sport.

## Result (ChatGPT reads the same issue)
- `ACCEPTED` within ~30 s with run ID and capture hash.
- Then `## RUN IT <sport> — request ...` with **DONE** + the model's card, or **FAILED** + block codes.
- `BLOCKED <code>` = nothing ran (bad schema, stale capture, unauthorized author…). Fix and repost with a new request_id.
- Each reply ends with a machine-readable JSON block (run ID, model SHA, capture SHA, counts, exclusion reasons).

Present the card from the DONE reply, positive-EV rows only, exactly as computed. If FAILED or
BLOCKED, say so; never substitute hand analysis.

## Delivery, retries, timing
- Fast path: the comment triggers the bridge within ~1 min. Backstop: a scan every 15 min picks up
  anything missed, stalled (>30 min with no result) or dropped from the Actions queue.
- Failed runs retry automatically up to 3 attempts; then a final FAILED. Unfinished requests
  older than 6 h end as EXPIRED. Every request gets exactly one terminal reply.
- Lines are plain decimals in whole or half points (`137.5`, not `1.375e2`); values outside a
  plausible range for the market are refused, never rewritten. Prices may be `170` or `+170`.
- Long cards are split across several comments: parts 1..n-1 are headed **PARTIAL**, only the final
  part says **DONE** and carries the terminal marker. Each part is marked `card part i/n · attempt k`. Use only the
  chunks whose attempt matches the `card_chunks` manifest in the terminal comment (it lists each
  chunk's sha256); chunks from an interrupted earlier attempt are leftovers.
- A malformed request (bad JSON, NFL, unknown fields…) gets one `BLOCKED` receipt naming its comment ID.
- Captures older than 6 h, rows captured after tip-off, and games already started are refused.
- Both triggers only fire from the workflow on **main**, so nothing runs live until PR #582 merges.
- Before each launch the bridge re-reads the queue and the clock, so a request finished by another
  job, or a game that started while it waited, is never run.

## Guarantees
- Only comments by `bighauss` on #583 start a run; bot replies never re-trigger; state markers count only when the bot wrote them.
- Request text never reaches a shell. Unknown fields, duplicate keys and bad IDs are rejected.
- Newest verified capture wins per market; same-timestamp conflicts drop both rows; duplicates,
  started games, stale rows, missing or one-sided prices on two-sided markets, unsupported markets and
  bad identities are listed as excluded, never silent. CFB markets need the line and both prices.
- Runs the unmodified `models/cbb/cbb_run_it.py` / `models/cfb/cfb_run_it.py`.
- Labeled PAPER / 0u / NON_COUNTED; does not write the canonical encrypted ledgers.
