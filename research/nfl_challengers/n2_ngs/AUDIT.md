# Point-in-time audit — NGS data for the N2-NGS challenger (Dec 6, 2026)

Written BEFORE any fit and before any outcome was joined to an NGS feature.
Pull: 2026-12-06T18:02Z, manifest in `ngs_manifest.jsonl` (hashes verified, 7/7
fail-closed pull tests pass).

## What the release contains (current vintage)

| File | Rows (REG) | Week-0 aggregate rows | Weekly rows | Seasons |
|---|---|---|---|---|
| ngs_receiving.parquet | 15,038 | 1,362 | 13,676 | 2016–2026 |
| ngs_rushing.parquet | 6,229 | 555 | 5,674 | 2016–2026 |
| ngs_passing.parquet | 6,091 | 443 | 5,648 | 2016–2026 |

Weekly player-weeks available: TRAIN 2018–2024 — receiving 8,997, rushing 3,721,
passing 3,724. Season 2025 — receiving 1,213 player-weeks (210 players), rushing 569
(80 players), passing 537 (64 players). Current season runs through 2026 week 13.

## Point-in-time discipline that IS constructible

- Weekly rows only; the week-0 season aggregates (1,362 / 555 / 443 rows) are never
  used — they contain the full season, including weeks after any historical game.
- For a game in week W, features are rebuilt season-to-date from weekly rows with
  week < W only. This arithmetic is fully implementable for every season 2016–2026.

## What can NOT be shown point-in-time — the honest limit

- The release is a SINGLE CURRENT VINTAGE. nflverse rewrites these files; a weekly
  row's values today are not provably the values that row carried before the game was
  played. No snapshot history exists before this build's first manifest entry
  (2026-12-06T18:02Z). **Strict point-in-time provability for historical weeks: 0%.**
  Arithmetic (week-filtered) reconstruction: 100% of weekly rows. The gap between
  those two numbers is exactly why the prompt's Step 2 gate exists.
- Qualification coverage is partial by design: of 2025 player-games with ≥ 3 targets
  (nflverse weekly stats), only 48.7% appear in the NGS receiving weekly file. The
  rest are NGS_NOT_QUALIFIED — feature 0 + flag, never imputed (qualification depends
  on usage, so imputing would leak hindsight).

## Consequence for the DEV design (decided here, before outcomes)

1. **The 2025 DEV holdout cannot be certified point-in-time** (vintage problem above),
   so under the prompt's own rule the backtest stops at a forward-only test.
2. **Independently, no 2025 DraftKings prop lines are retrievable.** The only real DK
   lines with outcomes anywhere in the repo are the PropLine cohort (2026 weeks 2–3;
   source file in the owner's Drive, results committed) and Rocky's captures
   (Nov 29, 2026 onward). The 2023–2025 "lines" in the prop-variance work are
   explicitly PROXY_LINES_NOT_SPORTSBOOK. A DEV scored "vs the DK no-vig market" for
   2025 therefore has no market to score against. Substituting proxy lines and calling
   it the market test is refused.

**Design as amended (pre-outcome):** fit f_NGS on TRAIN 2018–2024 as construction;
DEV 2025 does NOT run; the challenger is judged forward-only — from Dec 6, 2026 the
daily pull + manifest creates the vintage record, and challenger probabilities are
enrolled alongside N2 under the same gate on future captures (freeze < capture <
receipt < prediction < kickoff). Nothing is adopted. PAPER / 0u.
