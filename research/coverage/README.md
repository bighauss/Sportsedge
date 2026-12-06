# Coverage ledger and dashboard

Owner work order #57 c7448396260. **Measurement only. PAPER / 0u.** No model logic, no edge claims.

`coverage_ledger.py` reads the capture files actually present (private, local) and a declared model registry. It writes:
- `out/coverage_ledger.json`, machine-readable;
- `out/DASHBOARD.md`.

Both hold aggregates only: counts, times, medians. No prices, rows or names.

**Statuses**, assigned in this order:
- `NO_DATA`;
- `NO_PRICE`;
- `NO_MODEL` (no model forward-scored vs DK; retired and unmonitored models are named);
- `MONITORING` (preregistered forward scoring running);
- `CANDIDATE` (only once preregistered gates have passed; none today).

Every inventory cell is listed, including the missing ones.

**Measurements**
- Captures, last capture, rows, priced and two-sided rows, games.
- Overround: two-way exhaustive markets only. Never for outrights, top-N or matchups.
- Pregame-to-pregame movement: same identity, same date. Same-line |Δ no-vig p| and changed-line census.
- Hours to start: NFL via nflverse; others `NO_SCHEDULE_JOIN`.
- `verified_clv` is always `NO_VERIFIED_CLOSE` until a capture is verified as the close. A first-tip snapshot is
  not the close for later games.

**Side orientation (corrected 2026-12-06).** The first run said most blank-team spread and moneyline rows had
unknown orientation. That overstated it. The capture owner (Muse, #57) documents the convention for blank-team rows:
`over_price` = HOME, `under_price` = AWAY, line from the home side. The rows that actually flipped are the **Dec 2 CBB
close** file, a known one-off defect.

The ledger now checks the convention per file instead of assuming or rejecting it. For each game where the two team
totals differ by at least 1.5 points, the higher team total must be the ML favourite (shorter price) and the spread
favourite under the convention. First run with the arbiter:

| File(s) | Games checked | Agree | Disagree | Result |
|---|---|---|---|---|
| CBB Nov 30 – Dec 5, 8 files (excluding Dec 2 close) | 172 | 172 | 0 | convention confirmed |
| CBB Dec 2 close | 42 | 0 | 42 | whole file's side rows quarantined |
| CFB Dec 1 Tuesday open | 10 | 10 | 0 | convention confirmed |
| NFL lines/props files | 0 | — | — | no team totals: CONVENTION_UNCHECKED, side rows not paired |

One CBB game (Dec 3 close, Idaho @ Northern Colorado) is a near pick'em whose ML and spread favourites differ; its side
rows are quarantined as QUARANTINED_ML_SPREAD_INCONSISTENT. Orientation is never inferred from price ordering. A
future capture format with explicit team/selection IDs will be a versioned change with all readers updated together,
after Sunday N2 enrollment.
