# Preregistration: play-by-play team analytics as R2 covariates (research only, PAPER / 0u)

Written and committed **before** any evaluation code is run against outcomes. Nothing
below may be changed after the first evaluation run. Any later change must be logged in
RESULT.md as a deviation.

## Question
Does adding play-by-play team analytics to the NFL R2 game model
(`models/nfl/game_model_r2/nfl_game_model.py`, `R2_CFG` in `models/nfl/runit_nfl.py`)
make its out-of-sample **team-score** projections more accurate? This is a
projection-accuracy question only. No odds and no DraftKings data are used, and it makes
no claim about betting edge, +EV or CLV.

## Data (free, public, pinned)
- nflverse `pbp/play_by_play_{2019..2025}.parquet` and `schedules/games.csv`, all
  nflverse-data GitHub release assets. Each file's sha256 is pinned in `MANIFEST.json`.
  `evaluate.py` refuses any file whose hash differs.
- The raw files are not committed.

## Features (`features.py`)
These are built per team-game from that team's plays. Every feature for a game uses
**only plays from games whose `game_date` is strictly before that game's date**.

| Family | Raw rate per team-game | Model covariates (scoring team T, opponent O) |
|---|---|---|
| EDSR | early-down (down 1–2) success rate on `play_type in {pass, run}` with non-null `success` | T offense SR, O defense SR allowed |
| PROE | mean(`pass` − `xpass`) on `play_type in {pass, run}` with non-null `xpass` | T offense PROE |
| EXPL | designed-rush (rush=1, pass=0) share with yards ≥ 10; dropback (pass=1) share with yards ≥ 20 | T rush-expl off, T pass-expl off, O rush-expl allowed, O pass-expl allowed |
| RZ | share of drives (`fixed_drive`) reaching `yardline_100` ≤ 20 that end `Touchdown` | T RZ TD off, O RZ TD allowed |

- **Rolling window:** the team's previous 10 games in the data (any season, all game
  types), pooled as numerator/denominator.
- **Shrinkage:** each rate is shrunk to the league rate as `(num + k·lg)/(den + k)`. `lg` is
  pooled over all team-games strictly before the game's date. k is 100 plays for EDSR,
  PROE, rush-expl and pass-expl, and k = 15 trips for RZ. With no prior plays, the feature
  equals the league rate. If there is no league history either (the first date in the
  data), the feature is missing and enters the model as standardized value 0.
- **Model:** this is R2 unchanged (`R2_CFG`: QB-change, rest and weather, half-life 120
  days, ridge 8, ridge_cov 1.0, 3 prior seasons of history, weekly refit on games before the
  week's first kickoff). The chosen covariates are added. They are z-scored using the mean
  and SD of the training rows of each fit, and carry the same `ridge_cov = 1.0` penalty as
  R2's other covariates.
- **Hyperparameters are fixed a priori:** window 10, the k values above, and ridge_cov 1.0.
  **No tuning** happens on any season.
- Prior evidence: personnel/usage adjustments already tested worse (823 games). They are
  **not** rebuilt here.

## Splits
- The data starts in 2019, so the first season with full 3-season PBP-backed history is
  2022. Games from 2019 on are loaded. Training windows follow R2 (3 seasons back).
- **Development (descriptive only): 2022–2024**, all game types.
- **Holdout: 2025**, all game types. It stays untouched until the development run is
  committed, and is then run **once**. 2026 is not used.

## Metrics
- **Primary:** team-score MAE, with two rows per game (home and away), on games projected by
  both the baseline and the candidate.
- **Secondary:** margin MAE and total MAE, on the same games.
- **Baseline:** R2 exactly as `R2_CFG`, through a walk-forward identical to
  `nfl_game_model.walk_forward`. A test checks that it matches.

## Hypotheses and decision rule
- Five candidates, each compared with the R2 baseline: H_EDSR, H_PROE, H_EXPL and H_RZ (R2 +
  that one family), and H_ALL (R2 + all four families).
- Δ = MAE(R2) − MAE(candidate). Positive means the candidate is better.
- **Game-clustered bootstrap:** resample games with replacement, keeping both team rows of a
  game together. B = 2000, seed 20261226. The 95% percentile CI is reported. The two-sided
  bootstrap p is 2·min(P*(Δ* ≤ 0), P*(Δ* ≥ 0)), with a floor of 1/B.
- **Holm** correction across the 5 hypotheses, on the primary metric.
- **Decision:** a family (or ALL) is an **adopt-candidate** only if its holdout-2025
  team-score Δ > 0 and its Holm-adjusted p < 0.05. That is equivalent to its CI, at the
  Holm-adjusted level, excluding 0. Its raw 95% CI must also exclude 0. Otherwise the verdict
  is **not adopted**.
- An adopt-candidate is only a candidate. Any change to R2 or `runit_nfl.py` would need
  separate owner approval and the RISK_POLICY / Issue #10 gates. This study changes no
  official model.
- **Ablation (descriptive):** the holdout leave-one-family-out result from ALL
  (ALL minus family vs ALL) is also reported. It does not enter the decision.

## Known caveats (stated in advance)
- nflverse `xpass` and `success` (which is EPA-based) come from models nflverse fit on
  multi-season data, which may include the evaluation seasons. Their inputs are game
  situation only, with no team identity, but this is a mild hindsight risk in favor of the
  candidate.
- R2's QB-change flag uses the nflverse actual starter, a mild hindsight risk shared by
  baseline and candidate (a pre-existing R2 caveat).
- A null result means "no measurable projection gain at this sample size", not "no
  information".
