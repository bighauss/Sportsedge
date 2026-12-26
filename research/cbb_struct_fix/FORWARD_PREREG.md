# Forward preregistration: CBB-S1 on new games. PAPER / 0u

**Freeze:** the commit time of this file, which is also the commit of `PREREG.md`. The forward test
is registered **before** the retrospective hold-out is scored and runs whatever that hold-out says.
Parameters are frozen: `cbb_s1_params.json`, sha256 `1355991c740cdc027be59ddf0314ce72c03e47ccd7b5d4b2b0d4d1e524743d72`
(λ_e = 3, λ_p = 1, R = 14, HCA fixed at h0 = 5.094 per 100). Code: `cbb_s1.py` at this commit.
No refit, re-slice or parameter change after this commit. CBB card model weight stays 0; nothing
from this test reaches a card. A PASS is an accuracy result, not a play.

## Data (free, box scores only; no prices needed for the primary rule)
- **Source:** Barttorvik `2027_super_sked.csv` (game-level box scores with possessions; free, private
  research only, never committed or redistributed). One download per scoring run, by hand or by a
  single permitted request, with its sha256 recorded in the private report. Training and test games
  both come from this one file, so team identities stay consistent.
- **CBBD:** no CBBD call is part of this test. CBBD box scores may be used as a cross-check only
  **after 2027-01-01**, within the owner's call budget, and never in place of the registered source.
- No DraftKings, Odds API, ESPN, Kalshi or Polymarket data. DK lines are not required; a DK
  comparison would be a secondary read only if the owner supplies lines (otherwise `NO_PRICE`).

## Eligible games and stopping
- D1-vs-D1 games (Torvik rows whose type does not start with or end in `D2`) on or after
  **2027-01-02** (after the freeze and after the last hold-out day). Ratings and pace refit every 4
  days from 2026-11-12 on finals strictly before each freeze (`cbb_recal.build_rows`); a game counts
  when both teams have ≥ 3 prior finals, exactly as the baseline replica requires.
- Scored **once**, at the first of: 800 eligible games, or 2027-03-08 (before conference
  tournaments). `cbb_s1.py forward` refuses to score before either is reached and refuses any
  pre-start row. The first 800 by tip order count if more are available.

## Rule (same as the hold-out)
Primary: S1 total and S1 margin vs the frozen-method replica baseline, paired
`|actual − baseline| − |actual − S1|`, date-clustered bootstrap (10,000, seed 20261226),
two-sided p, Holm across 2, α = 0.05; PASS iff Holm p < 0.05 and both the date- and
game-clustered 95% CIs lie above 0.

    python research/cbb_struct_fix/cbb_s1.py forward --torvik 2027_super_sked.csv \
        --params research/cbb_struct_fix/cbb_s1_params.json \
        --prereg research/cbb_struct_fix/PREREG.md --out S1_FORWARD_LOCAL.json
