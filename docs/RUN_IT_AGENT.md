# RUN IT — how a coding agent runs the cards (Dec 13, 2026). PAPER / 0u.

For the current owner-controlled access boundary and returning-agent checks, start with
the [shared resource inventory](integrations/SHARED_RESOURCE_INVENTORY.md#returning-agent-handoff).
The commands below document native runner interfaces; they do not authorize live calls or establish
Control Center readiness. Never use the legacy public issue-comment bridge for private captures,
odds, cards, credentials, or provider output. Any example key setup below is for the authorized
runner only, never for distributing values to agents. Publish only approved counts and hold reasons.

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
- 1H SPREAD, TOTAL, TT and ML rows are priced by the frozen C1H model (`models/cbb/cbb_c1h_shadow.py`; prereg `research/cbb_first_half/PREREG_cbb_1h.md`, amendment A3). By owner ruling (Dec 13) they are **on the card**, ranked with the full-game plays under the same lane caps and labeled unvalidated.
  - 1H ML: `price_a` = home, `price_b` = away, blank line. A tied half is assumed to push.
  - They need the same game's FG main spread and total on the board (`NO_FG_ANCHOR` otherwise).
  - Any other 1H market is `NO_MODEL_C1H_SCOPE`.
- Use CBBD's full team names where DK abbreviates (e.g. `Cal State Northridge` for CSUN). Never use a fuzzy match.
- **Screenshot boards (the usual input when Muse is out):** screenshots show no DK event ID.
  1. Add columns `tip_utc` (CT tip + 6h) and `source=screenshot` to every row.
  2. Each game gets an audited `SCREENSHOT-` key, never presented as a DK ID. The key is given only when the game has exactly one FG SPREAD, TOTAL, TT_HOME and TT_AWAY, and the team totals agree with the spread and total within 2 points. That is what lets team totals price.
  3. 1H rows are tied to the same game by name and tip time.
  4. Every game that doesn't bind is listed on the card with its reason (`NOT_BOUND:MISSING_TT_AWAY`, `TT_INCONSISTENT`, ...).
  5. Keep the screenshot file, record its capture time (from the screenshot clock) as `--board-captured-utc`, and record the board CSV's sha256 in the report.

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

## NFL experimental sections (U1 props, D2 game/period/team) — PAPER / 0u

Run after the counted `models/nfl/runit_nfl.py` card; these never change it.
1. Build two private CSVs from the DK screenshots:
   - props `player,team,market,line` (prices may ride along; U1 never reads them);
   - game rows `home,away,market,period,side,line,price_a,price_b` (spread/moneyline/total/team_total; FG/1H/2H/Q1-Q4).
2. `python research/nfl_usage_props/cli.py --wh $WH --season 2026 --week 14 --freeze-utc <now> --lines props.csv --out u1.csv`
3. `python research/nfl_drive_sim/d2_board.py --wh $WH --board games.csv --freeze-utc <now> --season 2026 --out d2.json`
4. `python research/nfl_experimental_card/render.py --u1 u1.csv --d2 d2.json --hold-teams NO,MIA --out experimental.md`. `--hold-teams` lists teams whose QB is Out, Doubtful or Questionable (from the injury snapshot) and has no adjusted projection; every row for those teams is withheld. (props CSV carries `price_over,price_under`). Paste it below the card. Never mix them into counted rows or
   public posts (counts only). The warehouse must be refreshed (`research/nfl_warehouse`) before `--freeze-utc`.

### Setup and reproducibility (any agent)
- Python deps: `pip install -r requirements.txt pytest`. Only env var needed: `CBBD_API_KEY` (CBB). Without it CBB fails closed; no substitute source is allowed on the card of record.
- NFL warehouse, first run (~1.2 GB): `python research/nfl_warehouse/warehouse.py --seasons 2019-2026 --out $WH` (a range; a comma list is rejected). Pregame refresh: same with `--seasons 2026` (check that each required table says NEW/UNCHANGED, not FAILED; receipts in `$WH/receipts.jsonl`). For the schedule, use the `schedules` receipt selected by `warehouse.as_of(WH, "schedules", freeze_utc)`, not the newest file by filename. The receipt's observation must be strictly before the run freeze.
- Injury/QB check: `python research/nfl_injury_snapshot/snapshot.py --season 2026 --week W --games $WH/schedules/<newest>.csv --out PRIVATE_DIR`; QB rows with Out/Doubtful/Questionable give `--hold-teams`.
- Weather (informational, never changes probabilities): build `game_id,kickoff_utc,roof,lat,lon` from the schedule plus `research/nfl_venues/venues.csv`, then `python -m research.nfl_weather_flag.flag games.csv flags.csv receipts.json`.
- D2 is deterministic for a given warehouse, board, `--freeze-utc`, `--seed 20261213` and `--sims 20000` (defaults); params `research/nfl_drive_sim/params.json` (record `recalibration_20261213`). U1 params `research/nfl_usage_props/params.json`.
- D2 game-row markets: spread, moneyline, total, team_total (FG/1H/2H/Q1-Q4); STAT_OU with `selection` over/under and `side` home/away/game: team_yards, team_pass_yards, team_rush_yards, turnovers, fg_made, longest_fg, punts, first_downs, team_touchdowns, defensive_touchdowns; selection markets (blank `price_b` = one-sided): first_td_team, winning_margin (`params lo=;hi=`), three_way, odd_even, highest_scoring_half/quarter, race_to (`points=`), reach_x (`points=;mode=either|both`), halftime_fulltime, both_halves (`mode=win|cover[;h1_line=;h2_line=]`), exact_score (`home=;away=`), overtime, first_score_team, first_score_method. Anything else is skipped with its reason.
- Parity check between agents: same screenshots -> same board CSVs (compare sha256) -> same commands at the same main SHA -> compare output sha256 and the top rows.
