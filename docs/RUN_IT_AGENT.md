# RUN IT — how a coding agent runs the cards (Dec 13, 2026). PAPER / 0u.

Agents without a shell use `docs/RUN_IT_BRIDGE.md` (issue-comment queue). Agents with a shell
(Claude Code, Codex, Muse) do exactly this when the owner says **run it**. Every output that carries
DK prices stays in a private folder (0700 dir / 0600 files) outside the repo; public posts give counts only.

## 0. Before anything
- Note the board capture time from the screenshot's DK "Server Time" or Muse's capture stamp, and convert it to UTC.
- Transcribe every DK row exactly. If a price is unreadable, leave the row out and say so. Never guess a team, line or price.
- Map each game's lines by checking that the full-game spread and total agree with DK's two team totals
  (home TT − away TT ≈ −spread, and the TT sum ≈ total). A row that fails this check is held.

## 1. CBB (card of record: repo engine `models/cbb/cbb_run_it.py`)
Board CSV header: `sport,home,away,period,market,line,price_a,price_b`.

| Market | Line | price_a | price_b |
|---|---|---|---|
| SPREAD | **home** spread | home | away |
| ML | blank | home | away |
| TOTAL, TT_HOME, TT_AWAY | the line | Over | Under |

Rules:
- Full-game rows have `period=FG`. First-half rows use `period=1H` with the same columns (SPREAD = home 1H line).
- 1H SPREAD/TOTAL/TT rows are priced by the frozen C1H challenger in a separate **SHADOW, not card** section (`models/cbb/cbb_c1h_shadow.py`; prereg `research/cbb_first_half/PREREG_cbb_1h.md`). They need the same game's FG main spread and total on the board (`NO_FG_ANCHOR` otherwise). 1H moneyline is `NO_MODEL_C1H_SCOPE`. The card of record stays full-game only.
- Use CBBD's full team names where DK abbreviates (e.g. `Cal State Northridge` for CSUN). Never use a fuzzy match.
- Team totals need a DK event ID (`dk_event_id`). Screenshots don't show one, so team totals from screenshots stay `EVENT_ID_REQUIRED`.

```
CBBD_API_KEY=<key, or "proxy-injected" in the cloud env> python models/cbb/cbb_run_it.py \
  --board BOARD.csv --board-captured-utc 2026-12-13T00:44:42Z --season 2027 \
  --private-dir NEW_PRIVATE_DIR --out NEW_OUT_DIR --totals-order-verified
```

Reading the card:
- The ranked list uses the model's own EV. The **25/75 blend column is the CBB-parity read**.
- A model EV above about 20% means a large disagreement with DK, not an edge.
- Report every withheld row with its reason: orientation mismatch, neutral-site mismatch, owner exclusion, ML band, missing event ID.

## 2. NFL (runner `models/nfl/runit_nfl.py`)
```
python models/nfl/runit_nfl.py --board BOARD.json --history games.csv --asof-utc T --out NEW_DIR
```
- `games.csv` is nflverse `schedules/games.csv`, captured fresh.
- R2 fills QB change, rest and roof from it (#693).
- The validated card (weight 0) is usually empty. The experimental card (`experimental_card.json`, weight 0.25, CBB rules) is what gets reported, labelled `EXPERIMENTAL_CBB_PARITY_UNVALIDATED`.
- Prop windows (Muse's two-sided capture): `python research/nfl_props_two_sided/p2s_window.py --games BOARD.json --props CAPTURE.csv --history games.csv --asof-utc T --out NEW_DIR`
- Injury snapshot before each slate: `python research/nfl_injury_snapshot/snapshot.py --season 2026 --week W --games games.csv --out PRIVATE_DIR`. Capture only; nothing feeds the model.

## 3. Grading (after both sources are final)
- NFL card: `python models/nfl/runit_grade.py --run RUN_DIR --stream experimental --games-csv games.csv@UTC --espn summary.json@UTC --out NEW_DIR`
- NFL props: `models/nfl/runit_prop_grade.py`. It grades only when nflverse weekly stats and the ESPN box score agree.
- CBB: needs CBBD + ESPN (`cbbd_paper_ledger`). CFB: `models/cfb/cfb_run_it_grade.py`.

## 4. Report
1. Send the owner the card file privately.
2. Post counts only to the current coordination issue: plays, withheld by reason, input hashes, head SHA.
3. Never post prices, the board, or a play list with prices in a public issue.
