# CBB-H1 test plan: out-of-sample home-court advantage (challenger). PAPER / 0u

**Status:** test plan, written before the season-2026 design screen was run. The frozen engine
(`models/cbb/cbbd_native_score_model.py`, `models/cbb/cbb_pricing.py`, the `cbb_run_it.py` card
path) is not changed. H1 never makes a card pick. The registration time is this file's commit time.

## Defect (audit D5, `research/cbb_audit_20261221/AUDIT.md`, Dec 21 2026)
- The frozen model sets HCA = mean residual of prior non-neutral finals, with residuals taken
  against ratings fit on those **same** games (in-sample).
- Rating shrinkage plus buy-game scheduling (stronger team at home) inflate that mean. In a
  season-2026 point-in-time replica (`hca_pit.py`, weekly freezes Dec 1 – Mar 9) the in-sample
  HCA ran 10.0 → 5.3. The out-of-sample home edge implied by results was 3.72 (by DK lines 3.75).
  The frozen-method home-margin bias (actual − pred) was −3.67, margin MAE 9.90 (DK 8.87).
- Those numbers come from the exploratory audit. Nothing below is tuned on them: H1 has no free
  parameter apart from the frozen model's own `min_hca_games = 50`.

## Candidate CBB-H1 (fixed now)
**HCA = mean of prequential (out-of-sample) residuals of prior non-neutral finals.**

- Snapshot grid: the dates `2025-11-24 + 4k` for every integer k (the screen's own refit grid,
  extended backwards over the early season).
- For each prior final `g` (non-neutral, explicit flag), its snapshot is the latest grid date
  `s ≤ day(g)`. Ratings for `g` are fit **only on finals with `day < s`**, so `g` itself, every
  same-day game and every later game are excluded.
- Residual `r_g = (home_pts − away_pts) − (eff_home − eff_away) × poss_g / 100`, with the venue-
  blind ratings of that snapshot and `g`'s actual possessions (the frozen residual form).
- `r_g` counts only when both teams have ≥ 3 finals in that snapshot's training set (the same
  team-games rule as projection).
- At a freeze on day `F`: `HCA_H1(F) = mean(r_g : day(g) < F)`. Fewer than 50 residuals →
  `NO_MODEL:HCA_OOS_THIN` (no fallback constant).
- Everything else (ratings, pace, possessions, SDs, neutral handling, markets) is the baseline's.
  H1 changes the HCA number only.

## Design screen (season 2026, point-in-time)
- **Data:** CBBD `games/teams` box scores and CBBD `lines` (provider "Draft Kings": `spread`,
  `homeMoneyline`/`awayMoneyline` where present), season 2026. Private (0600, never committed);
  only counts and aggregate metrics are published.
- **Ratings:** CBBD adjusted ratings are not point-in-time, so both arms use the same
  **venue-blind ridge replica** (`points per 100 = mu + O_team + D_opp`, λ = 3, no HCA column),
  refit every 4 days on finals strictly before the window (the `hca_pit.py` "frozen method" fit,
  on the `cbb_pace_p1/screen.py` grid). Possessions: frozen form `pace_h × pace_a / league_pace`.
- **Arms:** baseline = frozen method (in-sample mean residual of all prior non-neutral finals,
  against the window's own ratings); H1 = as above. Same ratings and possessions in both arms.
- **Windows:** first test window starts 2025-11-24; teams need ≥ 3 prior games.
- **Split:** fit = tip-off before 2026-01-15; hold-out = 2026-01-15 to the end of the season.
  H1 has nothing to fit; the fit split is reported only. Every read below is on the
  **hold-out non-neutral** games (neutral games are identical in both arms).

### Preset reads (hold-out, non-neutral)
1. Home-margin bias (actual − predicted) and margin MAE: baseline, H1, DK close (−spread).
2. Mean HCA applied per arm, and its range over freezes.
3. Spread cover (games with a DK spread, pushes removed): log loss and Brier of
   `P(cover) = Φ((pred + spread)/12.5)` (the frozen fixed margin SD) for both arms. The capture has
   **no DK spread prices**, so the DK reference is 0.5 (log loss ln 2, Brier 0.25), labelled
   `NO_PRICE:SPREAD_VIG_ASSUMED_SYMMETRIC`.
4. Moneyline (games with both DK moneylines): log loss and Brier of `P(home win) = Φ(pred/12.5)`
   for both arms vs DK multiplicative no-vig.
5. Signal: slope of (actual − DK) on (model − DK) margin, 2,000-draw bootstrap 95% CI
   (seed 20261221), both arms.

### Survival rule for a forward window (decided now)
H1 survives only if, on the hold-out non-neutral games, **both** hold:
- |H1 home-margin bias| ≤ 0.5;
- H1 margin MAE ≤ baseline margin MAE.

Otherwise H1 is KILLED and recorded. Surviving does **not** claim an edge over DK: read 5
decides whether any model weight above 0 is defensible, and no card weight is changed here.

## Forward window (only if H1 survives)
- Every projected non-neutral game on each RUN IT card from the commit that wires H1 as a
  private sidecar (`challenger_cbb_h1.json` next to the card). No card or ledger change.
- 150 graded non-neutral games, two-source finals (CBBD + ESPN) as the card's grading uses.
- Reads: home-margin bias and margin MAE vs frozen and vs DK, spread-cover and ML log loss vs
  frozen vs DK no-vig on priced sides, and the slope of read 5.
- Harm stop at 75 games: H1 margin MAE worse than frozen by more than 0.3 points, or
  |H1 home-margin bias| > 2.0.
- Verdict: VALIDATED (owner's word required to promote) or KILLED.
