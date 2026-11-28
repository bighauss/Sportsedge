# RUN IT bridge — how ChatGPT runs SportsEdge

ChatGPT cannot dispatch workflows or push to main. It **can** post issue comments,
so a comment is the request and a reply comment is the result.

## Request (ChatGPT does this when the owner says RUN IT)
1. Get odds: read the owner's screenshots/PDFs, or Muse's capture if the owner pointed to one.
2. Transcribe every DK row exactly. Unreadable price → leave the row out and say so; never guess.
3. Post ONE comment on the **run-it-queue** issue (label `run-it-queue`) as the owner's account:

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
- `sport`: `CBB` or `CFB`. `NFL` returns `BLOCK_NFL_RUNNER_NOT_ON_MAIN` until the NFL runner merges.
- `capture_source`: `screenshot`, `pdf` or `muse`.
- CBB `board_csv`: header exactly as above (same format as `models/cbb/lines/*.csv`).
  Over 50 KB → split into parts: add `"part": 1, "parts": 3` …, header only in part 1,
  same `request_id`/`captured_utc` in every part, one comment per part.
- CFB: use `"lines_json"` (same shape as `models/cfb/lines/2026-11-21_dk.json`), single part.
- RUN IT ALL = one request per sport.

## Result (ChatGPT reads the same issue)
- `ACCEPTED` within ~30 s with run ID and capture hash.
- Then `## RUN IT <sport> — request ...` with **DONE** + the model's card, or **FAILED** + block codes.
- `BLOCKED <code>` = nothing ran (bad schema, stale capture, unauthorized author…). Fix and repost with a new request_id.
- Each reply ends with a machine-readable JSON block (run ID, model SHA, capture SHA, counts, exclusion reasons).

Present the card from the DONE reply, positive-EV rows only, exactly as computed. If FAILED or
BLOCKED, say so; never substitute hand analysis.

## Guarantees
- Only comments by `bighauss` on a `run-it-queue` issue start a run; bot replies never re-trigger.
- Request text never reaches a shell. Unknown fields, duplicate keys and bad IDs are rejected.
- Newest verified capture wins per market; same-timestamp conflicts drop both rows; duplicates,
  started games, stale rows, missing prices and bad identities are listed as excluded, never silent.
- Runs the unmodified `models/cbb/cbb_run_it.py` / `models/cfb/cfb_run_it.py`.
- Labeled PAPER / 0u / NON_COUNTED; does not write the canonical encrypted ledgers.
