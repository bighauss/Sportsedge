# Private NFL RUN IT rehearsal

This is a one-fixture, paper-only candidate. It orchestrates existing R2,
D2, and U1 without averaging them, changing their parameters or promoting
a selection. It is not a card-of-record replacement or public issue bridge.

```sh
python -m tools.nfl_private_run \
  --manifest /private/exact-fixture-manifest.json \
  --wh /private/nflverse-warehouse \
  --out /private/unique-settlement-ledger.json --draws 20000
```

Keep the manifest, its referenced files, warehouse and output outside any
repository. The manifest uses schema `nfl-private-research-run-v1`, with
`game_id`, `model_freeze_utc`, and three receipts: `quote`,
`prop_observation` and `inactives`. Each receipt has a local basename,
`file`, a `sha256` and `observed_utc`. The inactive receipt needs its
actual league `url`, and the player-observation receipt must specify the
exact `fixture_id`. A recorded observation is not proof a quote would
still be placeable. Do not hand-enter fictitious quotes. R2 accepts the
explicit `FULL_GAME_ONLY` scope for a complete set of observed full-game
pairs; absent half sides stay in the denominator. The packet does not
accept direct player-pricing rows in the legacy R2 board.

The wrapper checks team orientation, kickoff, freshness, the schedule,
the exact-week roster and both official inactive sections. Model source
receipts are recorded at the common freeze. A live wrapper must finish
before kickoff and refuses overwrites. It does not add guessed starting QB,
weather, shift inactive workloads or price a correlated parlay. For now it
requires the model freeze on the fixture's calendar date in UTC because the
unchanged canonical R2 runner uses a date-prefix fit boundary. Source-aware
post-freeze inactive exclusions are listed separately from U1 training.

R2 provides canonical forecasts and policies. D2 provides separately
labeled model probabilities for observed main lines from the same draw set.
U1 forecasts are restricted to stable weekly roster IDs and exclude
verified inactives; they are not joint outcomes with the D2 scores.
Public one-sided player observations are preserved as held with a reason,
never converted to two-sided prices. Unobserved families are named without
pretending the snapshot was exhaustive. No automatic wager, validation,
deployment, or CLV work.

First proof is a real private one-game rehearsal plus deterministic
manifest-integrity tests. A reviewed common runner for paired props,
correlated draws, additional markets/sports and settlement is still open.

## Optional paired player intake

A `paired_props` receipt accepts a distinct normalized array of actual two-sided
DK offers. As with other manifest inputs, preserve the operator's original
quote and identity evidence privately. Set the same exact DK event ID on
`quote.dk_event_id`, `paired_props.dk_event_id`, and every row; set
`paired_props.fixture_id` to the NFL game ID. Each row requires `offer_id`,
`book=DK`, `game_id`, `dk_event_id`, `team`, `gsis_id`, `period=FG`,
`capture_kind=MAIN`, `settlement=DK_FG_STAT_OU`, `market`, `line`,
`captured_utc`, `price_over` and `price_under`. Quotes and supplied crosswalk
metadata are not independently authenticated merely by hashing the array.

The adapter emits two dispositions per attempted pair. It rejects ambiguous
duplicates, implausible pairs and stale or wrong-fixture input. The existing
U1 distributions price only exact supported pairs with integer pushes preserved.
Both sides stay paper-only. It holds unverified QBs, officially inactive
players, changed-team roles, and teams with affected skill workloads until a
validated redistribution path exists. It does not infer a complement from a
one-sided tracker observation or price an SGP.

The report's `coverage_census` separates observed sides from uncaptured
first-half slots. It checks the 12 canonical slots, every tracker observation,
and both Over and Under dispositions for every paired input, including
rejected inputs. A missing, duplicated, or invalid disposition blocks output.
Source-level counts are not a market-unique count: an offer can be observed
in both the public tracker and a separately received exact pair.

## Optional paired score markets

A separate `paired_games` receipt can carry already verified DraftKings
team totals (full game and modeled periods) and second-half/quarter totals
and spreads. It has the same fixture/event and digest fields as paired
props. Each row carries `offer_id`, `book=DK`, `game_id`, `dk_event_id`,
oriented `home` and `away`, `captured_utc`, `market`, `period`, `side`,
`line`, `price_a`, `price_b`, `settlement=DK_NFL_SCORE_PAIR` and an
observed `capture_kind` (`MAIN` or `ALT_STRAIGHT`, not parlay-only).
Spread A is home, B is away, and `opposite_line` must mirror `line`;
totals use Over A, Under B, and team totals need the exact home or away team.

Both dispositions come from the same pregame D2 draws and retain pushes.
This is supplemental research coverage only, not a canonical R2 change.
Do not turn an unsupported game special, SGP-only quote or one-sided
observation into a two-sided straight market.

For a captured ladder with no verified straight eligibility, set
`capture_kind=ALT_RESEARCH` and preserve `original_market` as `Alt Spread`,
`Alt Total` or `Alt Team Total`. A guarded full-game ladder can now be part
of the same `paired_games` receipt and use the runner's original draw set.
It is counted as `MODEL_ONLY_ALTERNATE`; only each side's marginal win/push
probabilities are reported. No quote, market benchmark, EV, SGP or staking
decision is emitted for it. Missing side, wrong original label, duplicated
research rung or mirrored spread mismatch all hold the row.

Exact first-half main lines in a complete canonical board now report a
separate half D2 marginal beside R2, including the half tie for moneyline
and the integer-line push for totals/spreads. Research-only first-half
ladder pairs also use only first-half points. Partial full-game-only
boards still emit no D2 probabilities for uncaptured half rows.
