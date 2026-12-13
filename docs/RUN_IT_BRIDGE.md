# RUN IT bridge — how ChatGPT runs SportsEdge

ChatGPT cannot dispatch workflows or push to main. It **can** post issue comments,
so a comment is the request and a reply comment is the result.

## NFL: private execution only

Never paste an NFL board, prop file or card into public issue #583. Both hosted queue modes reject NFL
before the model runs. For a private regular-season game-board run, retrieve the request and original
capture from an authorized private location, verify their bytes, and refresh the private warehouse
before running. Set the request's `captured_utc` from the capture receipt, not the current clock.
The private route checks the captured schedule and refuses ambiguous, completed, or already-started games.

```sh
umask 077
python tools/run_it_nfl_private.py --request PRIVATE_REQUEST.json --request-sha256 VERIFIED_SHA256 \
  --warehouse PRIVATE_WAREHOUSE --out NEW_PRIVATE_OUTPUT
```

The private request uses the existing NFL schema with `games_csv` in D2 format, `week`, and optional
`hold_teams`. Prop intake remains blocked here until fixture, roster and inactive source checks are wired.
The existing D2 model produces `nfl_card.md` and the wrapper writes a hash-only
`private_run_receipt.json`. Deliver the card only to the owner through an authorized private channel.
A live warehouse refresh is not a historical replay of an earlier freeze.

## Legacy CBB/CFB request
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
- `sport`: `CBB` or `CFB`; the public queue blocks NFL.
- `capture_source`: `screenshot`, `pdf` or `muse`.
- Side order is part of the contract: SPREAD/ALT_SPREAD/ML `price_a` = away, `price_b` = home;
  TOTAL/ALT_TOTAL/TT_HOME/TT_AWAY/BOTH_TEAM_TOTAL `price_a` = **Over**, `price_b` = Under;
  `PLAYER_*_AT_LEAST` `price_a` = yes, `price_b` blank. The bridge passes `--totals-order-verified` on that basis.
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
