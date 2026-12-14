# Private PGA replay

`run_pga_research` is an owner-local replay of the existing uncalibrated
tournament simulator (2,048 draws, fixed seed). It is not a canonical card,
live market connection, registry worker, or settlement path.

Supply an exact clean checkout, an approved model hash, and an immutable
input manifest with `event`, `field`, `odds`, and `pga_context` files. The
`odds` digest is the snapshot pin. The context declares local observation
clocks for the other three inputs, no later than the freeze. The event
declares its ID, first tee UTC, rounds, cut round/size, course par and
common standard deviation. The field is a list of original simulator
player records. The replay does not create or upgrade source attestations.

Every board element has one retained output disposition. Model-only
probabilities are limited to yes-side tournament outrights, top 5/10/20
and make/miss cut where the format supports a cut. Duplicate, unknown,
late, unmatched and unsupported offers remain visible. Fractional
outright win allocation is a simulator output, not a dead-heat payout.
No validated weights, sportsbook fair odds, wager or official ledger
entry is produced. One private immutable report is published per run ID;
reruns recompute before verifying the same bytes. Returned metadata excludes
quotes and probabilities.

Settlement needs independently bound provider results, including player
and event identity, playoff winners, ties and withdrawals where relevant.
The existing forward evaluator consumes already-settled binary outcomes;
it is not a source grader and does not implement dead-heat payouts.
