# CBB player props from ESPN participation: preregistration (PAPER / 0u / NON_COUNTED)

Owner priority: #57 c7439380846 (props engine first). Source spec: #57 c7438441397, Stream 2.
This is a research engine. It selects no delivered pick, stakes nothing, and is not adopted.
Adoption would require beating both the current path (there is none for CBB props) and the market, out of sample.

## Fixed before any prop capture was priced (this commit)
- **Source:** ESPN men's college basketball player box scores, via the free sportsdataverse mirror
  (`espn_mens_college_basketball_player_boxscores/player_box_2027.parquet`). The file's sha256 is on every output.
  Fields used: athlete_id, team_id, game_date(_time), minutes, points, rebounds, assists, 3PM, did_not_play.
- **Point-in-time:** a slate dated D (Central) reads only box rows with `game_date < D`.
- **Engine** (`engine.py`): W_LAST5 = 0.6, MIN_GAMES = 3, K_MIN = 50 minutes (points, rebounds, assists) and 0 (3PM).
  No 200-minute rescale.
  - A player absent or DNP in his team's latest game is `AVAILABILITY_UNCERTAIN` and is not priced.
  - These constants were chosen on the **Nov 15–29 development window only** (18-variant grid:
    `results/dev_grid_20261129.json`). Dispersion PHI comes from the same window (`results/walkforward_phi_20261129.json`).
    Development MAE vs the naive season average: points 4.132 vs 4.164, minutes 5.712 vs 5.739, 3PM 0.693 vs 0.692.
    The engine was selected on this window, so these numbers are not evidence.
- **Event:** DK ladders are milestones: `stat >= ceil(line)`. A player who does not play voids the row (DK rule).
- **Arms on every priced row:**
  - **U:** unreconciled.
  - **R:** points scaled to the consumer r1 team projection, and rebounds/assists/3PM scaled by r1 possessions over
    the team's adj tempo. R runs only with a pre-tip Torvik snapshot whose receipt hash and date match, plus
    ESPN's neutral flag. Otherwise it is labelled `NOT_AVAILABLE_*`.
- **Market baseline:** DK CBB ladders are over-only, so no de-vig is possible. The baseline is the vig-included
  implied probability. That makes it biased high and easier to beat: **beating it is necessary, not sufficient.**
  Two-sided rows, if they appear, are de-vigged (POWER_V1) and reported separately.

## Forward test (counts from the Dec 5 slate on)
- **Inputs:** Each slate's DK prop captures, priced with the box file as it stood before that slate (`box_max_date_used < D`).
  Graded from the next day's box file.
- **Primary:** Brier, arm U vs the market baseline on the same graded rows. Paired difference with a game-clustered
  bootstrap (2000 reps, seed 20261205).
- **Secondary:** arm R vs arm U on rows where both exist (tests the owner's reconcile-to-team-totals requirement). k = 2, α = 0.025 each.
- **Checkpoint:** at least 300 graded rows, 10 slates and 30 games. Before then the CIs are reported, but no verdict is given.
- **Kill rule:** at the checkpoint, if the model's Brier is not lower than the market baseline with the CI excluding 0,
  the report says "does not beat the market". No re-tuning on graded slates. Any change is a new version with a new prereg.
- **Model-EV>0 units** are reported as a diagnostic only. Rungs of one player's ladder are correlated, so inference
  clusters by game.

## Retro check (NOT counted)
The Dec 4 captures (`cbb_lines_20261204_morning.csv` and `_close.csv`, two games) are priced with box rows before Dec 4
and graded with the Dec 4 box. Their outcomes already existed when this engine was frozen, but the engine was not fit
on them. They are reported as a retro check and excluded from the forward checkpoint.

## Named missing inputs
- No free CBB injury feed. Late scratches are covered only by the "absent in latest game" rule.
- No two-sided DK CBB props, so there is no fair market probability.
