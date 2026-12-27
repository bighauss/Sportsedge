# NFL RUN IT complete-denominator ledger

`runit_ledger.py` wraps the frozen v3 RUN IT pricing (formulas, constants and the total-filter rounding reproduced; see the boundary note below) so that every attempted offer gets one ledger row before any filter.

- Each game produces 12 market directions. Each prop produces exactly one row. Input rows that are missing a field, duplicated, unsupported, or for a game not on the slate are kept as `rejected_input` with a reason. A well-formed game that is rejected (duplicate, no projection, bad projection, pricing error) keeps all 12 of its original offers as separate rejected rows, with selection and odds; only an input too malformed to enumerate collapses to one summary row.
- `filtered_contradicts_projection` rows keep their full-precision `model_p`, `raw_ev` and `blended_ev`.
- `qualifies` is the v3 card rule: raw EV between 2% and 25%, blended EV above 0, deduplicated by signal in blended-EV order. `on_image` / `display_rank` is the display subset: the top 20 by raw EV, with at most 3 props per game. That rule was reconstructed from the v3 card and matches it row for row (20/20).
- v3 labeled in-range rows with blended EV ≤ 0 as `deduped_same_signal`. The ledger labels them `nonpositive_blended_ev`.
- Malformed offers never abort the batch. Odds of 0, odds under 100 in absolute value, non-numeric, NaN or bool odds; empty or one-team `game` lists; unknown teams; invalid lines; bad projections; and any pricing exception each become a retained `rejected_input` row with a reason, and valid offers keep pricing.
- Total direction filter: by default (`legacy_note_rounding=True`) the ledger reproduces v3, which compared the one-decimal projection from `note`. A 44.54 projection against a 44.5 line filters **both** Over and Under. `legacy_note_rounding=False` compares at full precision and is a separate, versioned correction, not v3. On Week 11, both settings give identical statuses (the closest total is 0.22 from its line).
- Known v3 limitations are recorded on each prop row rather than fixed: `scaling=whole_game_total_ratio` and `vig_basis=assumed_one_sided_1.045`.

Frozen v3 is not modified. Private quotes and the Week 11 reconciliation live only in private Drive storage.

## Team totals and alternate lines (`extra_markets.py`, Dec 20 2026)

The `runit_nfl.py --board` JSON accepts an optional `extra` list, one DK offer pair per row:

```json
{"book": "DK", "game": "SEA@PHI", "market": "Team Total", "team": "SEA", "line": 24.5, "over": -115, "under": -105}
{"book": "DK", "game": "SEA@PHI", "market": "1H Team Total", "team": "PHI", "line": 7.5, "over": -110, "under": -120}
{"book": "DK", "game": "SEA@PHI", "market": "Alt Spread", "team": "SEA", "line": -7.5, "odds": -150, "opp_odds": 125}
{"book": "DK", "game": "SEA@PHI", "market": "Alt Total", "line": 44.5, "over": 130, "under": -160}
```

Also accepted: `1H Alt Spread` and `1H Alt Total`. Every offer appears in the ledger, priced or rejected with a named reason (`NO_MODEL`, `NO_PRICE`, `NO_MAIN_GAME`, `BAD_TEAM`, non-DK book). The main-line spread and total holds propagate to these rows. Pricing basis and validation are in `research/nfl_team_totals/RESULT_ttk.md`. PAPER / 0u.

## Grading a run (`grade_runit.py`, Dec 21 2026)

```
python3 models/nfl/grade_runit.py <out_dir> <espn_scoreboard.json> [--summary <espn_summary.json> ...] [--write grade.json]
```

This grades the experimental plays, the withheld rows and the second-opinion leans of one runner output at notional 1u each. It is PAPER / 0u. Inputs are local files only: the ESPN NFL scoreboard for the date, plus ESPN game summaries for any game with prop rows.

Settlement rules:
- Only games from the run's US Eastern date to seven days after it count, so a rematch or an old scoreboard cannot settle a row.
- Full-game markets include OT.
- 1H is Q1 + Q2, and the quarters must add up to the final.
- A moneyline tie, full game or 1H, is a PUSH because these are 2-way markets.
- A prop wins when the stat is at or above the "k+" threshold.
- Anything that cannot be settled is `NO_RESULT` with a reason and is never guessed. The reasons are: game missing, duplicated or not final; no 1H scores; unparsed selection; no box score; player not found or ambiguous; stat missing; unsupported prop.

Grade outputs carry prices, so keep them in private storage.

## Pre-run QB check (`qb_check.py`, Dec 21 2026)

```
python3 models/nfl/qb_check.py --board board.json --history games.csv --asof <UTC> --charts <dir> --fetch
```

Run this before `runit_nfl.py`. It compares the nflverse listed QB with ESPN depth charts, saving the raw bytes, sha256 and UTC capture time in `<dir>/manifest.json`.
- It only warns. On a disagreement, set `away_qb_new`/`home_qb_new` on the board after confirming with news.
- Why it's needed: nflverse listed the wrong QB for 24 of 446 2026 team-games (`research/nfl_qb_source_audit/RESULT.md`).
