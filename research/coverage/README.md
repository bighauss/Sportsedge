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

**Data-quality finding (first run, 2026-12-06):** CBB/NFL spread and moneyline rows (and their 1H/alt variants)
mostly have a blank `team`. Which side `over_price` prices is not recorded, and it flipped between captures. For
example, several Dec 2 CBB moneylines show the same prices with sides swapped between morning and close. These rows
are counted as `orientation_unknown_rows` and never paired. Any other pipeline that pairs or grades these rows should
check its orientation assumption.
