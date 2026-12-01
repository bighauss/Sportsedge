# Backtest Harness Audit Note — 2026-11-30 21:49 CT

PAPER / 0u.

## #625 NFL (current head 0e173fa3)
Substantial expansion of the backtest harness beyond the initial eligibility fix:

- Added dedicated CI workflow (`.github/workflows/nfl-prop-variance-prior-role.yml`) that runs regression tests + checksum-verified public historical data replay and uploads the revised report as an artifact.
- Governance JSON for the high-risk agent change.
- Provenance hashing of inputs against pinned SHA256 manifest (`replay_provenance`).
- Common-support filtering for paired distribution metrics.
- Paired week-cluster bootstrap comparing empirical vs fixed/power-normal distributions.
- Explicit excluded-forecast ranges and supported bins.
- Schema v2-prior-role with full provenance block.
- Large revised JSON report committed (`nfl_prior_role_common_support_v2.json`).

The core eligibility leakage is fixed (prior-only opportunity EWMA). The harness now supports reproducible, hashed historical replay and paired distribution evaluation. Still draft/unstable. Pending independent confirmation of the replay artifacts and any remaining open items from the status summary.

All remains NON_COUNTED.