# PREREG WL1: recency workload model vs DraftKings player props (PAPER / 0u)

Written 2026-12-26 UTC, **before** any model probability is computed on the rows below.

## Question
Does the recency-weighted workload model (Dec 25 review; `research.nfl_player_check.replay.forecast`) add information to DraftKings' two-sided player-prop prices?

## Data
- **Prices and outcomes:** private `nfl_prop_rows.json`, sha256 `4a045c90ca80f2f2…`.
  - It comes from the DK captures `nfl_props_20261129_morning.csv` (sha256 `054b97f8…`) and `nfl_props_20261203_primetime_close.csv`.
  - 2 slates: 2026 Week 12 Sunday (11 games) and Week 13 Thursday (KC@LA).
  - **Rows used:** status `GRADED` and market in {Receptions, Receiving Yards, Rushing Yards, Rush + Rec Yards, Passing Yards, Passing TDs, Pass Attempts, Completions}.
  - **Rows not used:** Anytime TD, because the model has no TD allocation.
  - Market probability: the row's `p_market`, DK's proportional no-vig Over probability.
  - Outcome: the row's `actual`, hashed box score. The Over wins iff `actual > line`.
- **Player history:** main's public `nfl/research/data/player_compact` (3 sha-pinned parts).
  - Only the same season and weeks strictly before the target week.
  - The capture-date-to-week mapping is from nflverse games.csv: 2026-11-29 → Week 12, 2026-12-03 → Week 13.
- **Disclosure:**
  - These price rows were already used for the Dec 5 market baseline, the reconstructed P1 benchmark and the N1 props test, which failed against DK.
  - Outcomes are in the file. No WL1 probability has been computed on them.
  - The result is **exploratory**, whatever it shows.

## Model (frozen)
- **Opportunities:** `forecast(..., challenger=True, trend=False)` (decay 0.8, no snap trend), with the replay's inputs. That means a roster proxy of players seen in the team's last 3 games, team totals equal to the mean of its last 8 games, and at least 4 prior team games.
- **Per-opportunity rates:** the player's sums over his prior same-season games (≤ 8 team games), shrunk toward the league position mean for the same season and weeks before the target, with a pseudo-count of 20 opportunities.
  - Catch rate and yards per target: per target.
  - Yards per carry: per carry.
  - Completion rate, yards per attempt and TD per attempt: per pass attempt.
- **Means:**
  - receptions = tgt·catch
  - rec yds = tgt·ypt
  - rush yds = car·ypc
  - rush+rec = rush yds + rec yds
  - attempts = att
  - completions = att·comp
  - pass yds = att·ypa
  - pass TDs = att·tdr
- **Distributions:**
  - Counts (receptions, completions, attempts, pass TDs): Poisson.
  - Yards: Normal with sd = cv·mean, using the frozen cv from `models/nfl/runit_ledger.py` `PROP_MARKETS` (Rec .65, Rush .5, Rush+Rec .5, Pass .28).
  - P(Over) = P(X > line), clipped to [0.01, 0.99].
- **Join:** the prop's player name to the compact `player_name` on the same team.
  - Names are normalized: lowercase, punctuation and Jr./Sr./II/III dropped, and the first name may match its initial.
  - Exactly one match is required. Rows that can't be used are counted and excluded:
    - `NO_MATCH`: no matching player, or more than one.
    - `NOT_PROJECTED`: the player is outside the roster proxy, or has no supported field.

## Test
- **Primary:**
  - Blend = 0.25·model + 0.75·market, the CBB-parity weight, which is not tuned.
  - Δ = mean log loss(blend) − mean log loss(market) over included rows.
  - Game-cluster bootstrap: 10,000 resamples of games, seed 20261226, 95% interval.
  - **PASS iff the upper bound < 0.**
- **Secondary (descriptive only):**
  - Model-only Δ log loss and Δ Brier.
  - Per-market Δ.
  - Rule: take the side where |model − market| ≥ 0.08, 1u flat at the captured price, and report the record and ROI.

## Power and use
About 400 rows in 12 games, correlated within games, gives low power. A FAIL does not show the model is useless. A PASS would be exploratory because the data was reused, and it would need a fresh, two-sided, prospective capture to confirm.

No adoption, card change or promotion follows from any result.
