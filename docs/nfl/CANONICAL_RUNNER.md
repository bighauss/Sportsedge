# NFL canonical runner — PROPOSAL (needs Isaac approval)

## Today: three paths
| Path | Margin | Total | Pricing |
|---|---|---|---|
| Drive `sportsedge_nfl_wk11_run_v3.py` | ratings-only | regressed season stats | plain normal |
| `engine/sportsedge_v5.py` | from board home/away_proj | sim | v5 sim + power devig |
| `engine/run_nfl.py` (PR #472, unmerged) | wraps v5 | wraps v5 | 30/70 model/market blend, 6-pt per-quote hold, prob guard 1.5x / 0.67x / 12pp, MODEL_ONLY split |

Same lines can give different plays depending on which script an agent picks. That is the bug.

## Proposal: one path
1. **Projections builder** -> `projections.csv` (home,away,home_proj,away_proj). Must use season stats, pace, injuries/inactives, travel, weather (RUN IT STANDARD). The v3 ratings-only margin is retired.
2. **`engine/nfl_build_board.py projections.csv lines.csv board.csv`** -> v5 board, `team` filled on every prop, rejects yardage lines < 1.5 and implausible two-sided pairs (de-vig outside 3-97%), prints every reject.
3. **`engine/run_nfl.py board.csv`** -> card (v5 underneath, PR #472 guards on top).

Nothing else prices NFL. The Drive v3 script is kept read-only for reference.

## Input provenance (Dec 7, 2026 — audit fixes F1-F3)

Step 2 enforces point-in-time discipline at ingestion, so both inputs carry
provenance stamps:

- `projections.csv` adds `game_date` (YYYY-MM-DD), `asof_ts` (ISO 8601, when
  the projections were produced), `producer` and `model`. The step-1 builder
  is therefore a named producer: `producer/model` is stamped on every board
  row as its model pin, and `asof_ts` must precede the game's kickoff and the
  run's forecast cutoff or the game's rows are rejected.
- `lines.csv` adds `game_start` (ISO 8601 kickoff), `capture_time_ct`
  (ISO 8601 capture time) and `book`, with the same pre-kickoff/pre-cutoff
  rule per row.
- The run writes `board.picks.csv` (the board in the Phase 0 close-joiner's
  picks vocabulary) and `board.manifest.json` (run id, input/output SHA-256s,
  the cutoff used, per-game provenance, every rejection) beside `board.csv`.
  Board rows carry lineage columns (event_id, forecast_created_at, runner
  version, git SHA, feature snapshot id/as-of, schema version); v5 reads the
  board unchanged.

## Props
Today prop mean = market mean x (model total / market total)^elasticity, i.e. a shaded copy of the market. Challenger in `research/nfl_props_usage/` (usage x share x efficiency) is a research lane only until it shows value against real prop lines.

## Not changed
`sportsedge_v5.py` and `run_nfl.py` are untouched. PR #472 must merge first for step 3.
