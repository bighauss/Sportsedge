# Bulk CFBD historical results → private CFB training

`models.cfb.cfb_bulk_results.normalize` accepts one season's retained CFBD
`/games` JSON and a CFBD team directory export. Use the authorized CFBD
acquisition route and keep the untouched bytes private. This adapter does
not call the API, obtain credentials, scrape a sportsbook, or mix
historical archives into the prospective capture store. The existing
prospective capture store is intentionally not a historical importer.

The separate reviewer manifest pins provider, season, both byte digests
and actual UTC observations. It must declare `REVIEWED_ORIGINAL` only
after an operator verifies the upstream captures. The registry checks
the reviewed pin; it cannot authenticate publisher, access terms or
timestamp claims itself. The two exports need not have the same clock:
the normalized result becomes available no earlier than the later of
both observations. It is not backdated to the finish time or copied from
the schedule start. No comparison using a cutoff before that bound
can train on it.

Reuses the PIT assembler's canonical CFBD event and team IDs. Each full
game needs exact roster-directory team ID/name matches, known kickoff and
neutral-site flags, FBS teams on both sides, and a valid completed modern
score. If provided, period sums must equal final scores. Duplicate IDs,
ambiguous simultaneous matchups, unresolved teams, nonfinal games and
excluded classifications stay in the original-row census; no first-copy
wins. The season census covers only the supplied export, not claims of
complete league history.

Keep the returned private `manifest` plus content-addressed `payloads`.
They can go directly into `cfb_pit_training.snapshot` or `fit_ratings`; the
records carry the original-game, team-directory and review hashes for
traceability. Do not substitute this output for a frozen prediction,
pregame feature vintage, independent source result pair, or validated
DraftKings record. Time-aware training still enforces the fit cutoff.
The public SportsDataverse NCAA/ESPN releases are a separate candidate
for drive/possession ingestion; verify publisher and terms and build a
source-specific event bridge rather than labeling their data CFBD.

No frozen model or CBB/NFL operations change.
