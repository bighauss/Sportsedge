# PREREGISTRATION: P1R-U, a usage-tier outcome table for NFL player props (vs P1R-B and DraftKings)

Owner go, #57, 2026-12-06: build plus test spec only, **not adoption**. PAPER / 0u / NON_COUNTED.
N2 (Weeks 13-18) and every frozen file stay unchanged: `p1_reconstructed.py`, `p1r_b.py`, `baseline.py`, the P1 projector
and `empirical_ratio_pricer.py` are imported read-only. No P1R-U probability appears on a card or affects a ranking.

## Defect and construction
- **Defect.** P1R-B prices with one table of outcome/forecast ratios per forecast-size bin, fitted on every
  player-game. Within a bin, low-usage players' zero games pull the distribution down for the starters DK lists.
  On TRAIN seasons only (2018-22), receiving yards with a 25-50 yard forecast have these median ratios:
  - target share < 12%: 0.61
  - 12-20%: 0.84
  - 20% or more: 1.03

  Evidence: `research/nfl_opportunity/` on `claude/capture-integrity-check`, and PropLine holdout means
  (model 0.42-0.44 vs actual 0.47-0.51).
- **P1R-U.** It has the same projection as P1R-B (P1, HL=8, K=1, prior games only), the same forecast bins and the same
  TRAIN seasons 2018-2022. Inside each bin, it splits by **usage tier**: the mean per-game share over the player's last
  4 or fewer games strictly before the game.
  - Receiving yards and receptions use target share, with tiers < 12%, 12-20% and ≥ 20%.
  - Rushing yards uses carry share, with tiers < 25%, 25-50% and ≥ 50%.
- **Fallback.** A (stat, bin, tier) cell with fewer than 200 TRAIN rows is not stored. That row is priced with P1R-B's table
  and flagged `TIER_FALLBACK`.
- **Base-table check.** The base table must hash to P1R-B's `7633266a…`; the build stops otherwise. It did match.
- **No m1/m2.** N2's injury and depth multipliers are deliberately not included. P1R-U isolates the table change, so P1R-B is
  its exact matched comparator.

## Frozen artifacts (this commit)
- Code: `p1r_u.py`, file SHA-256 `acfbd81f…`. Tests: `test_p1r_u.py`, 5 synthetic.
- Table: `results/p1r_u_table_20261206.json`.
  - File SHA-256: `3e61a815beb6f94070b62cc0de38ad4f365a11f4e611e8ddb586a5c644709ffc`.
  - Canonical table hash: `eebb3e0cd32e6168fc6793c08f17639139279fdaad600927625762fb235f6bd3`.
- DEV, descriptive only, no market: `results/p1r_u_dev_20261206.json`.
  - Seasons 2023-25, event Y > (forecast rounded down + 0.5).
  - In every tier, mean P(over) moved toward the actual rate and Brier fell slightly. For example, receiving yards in the
    HIGH tier: actual 0.443, P1R-B 0.424, P1R-U 0.453; Brier 0.2475 → 0.2465.
  - This is not evidence against DK.

## Forward rows (fixed)
- **Rows.** Exactly the rows **N2 enrolls**: receipt-verified DK rendered-page captures, public record pushed before
  kickoff, under N2's gate. Only these markets count: Receptions, Receiving Yards and Rushing Yards. Passing Yards has
  no tier, so P1R-U equals P1R-B there; those rows are counted, not scored.
- **Games.** Only games kicking off after this commit's push time count. The first are the Week 13 Sunday games.
- **Settlement and market price.** Both follow N2.
  - Settlement uses nflverse weekly stats, with ESPN as a cross-check; disagreements over 0.5 are excluded and counted.
    Pushes and voids are counted, not scored.
  - The DK probability is N2's no-vig over (`POWER_V1`, frozen v5).
- **Point in time.** Forecasts and tiers use stats with (season, week) < the game's week only. The stats file is a
  later vintage, and stat corrections to earlier weeks may differ; the file hash is recorded.
- **Exclusions.** Rows are counted by reason, never dropped silently:
  - player ID not unique;
  - fewer than 3 prior games;
  - position/market mismatch;
  - no week match;
  - pricer refusal.

## Tests (k = 2, α = 0.025 each)
Both tests use a game-clustered bootstrap with 2,000 reps and seed 20261205, and the same rows for all three
probabilities.
- **U1:** Brier(P1R-U) − Brier(P1R-B) < 0. It passes if the upper end of the 97.5% interval is below 0.
- **U2:** Brier(P1R-U) − Brier(DK no-vig) < 0. It passes on the same condition.

**Stopping rule (same as N2).** Run once there are at least 300 scored rows from at least 20 games, or after
regular-season week 18, whichever comes first. Before then, counts only.
- Under 30 games: EXPLORATORY.
- Under 5 games: withheld.

If DK prop captures stop, the result is `BLOCKED_NO_FORWARD_CAPTURES`, not a pass or a fail.

## What results mean
- **U1 pass, U2 fail.** The usage split fixes part of the defect but still loses to DK. It stays a research input, with
  no card use.
- **Both pass.** It becomes eligible for independent review and a separate owner decision. Nothing is adopted
  automatically, and staking stays 0u.
- **U1 fails.** The construction is retired. It is not re-cut with other tiers, lags or cuts.
- A Brier or log-loss gain is a statistical result, not proof of profit. CLV and price-level checks remain separate gates.
