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
