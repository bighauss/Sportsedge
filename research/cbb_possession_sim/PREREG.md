# Preregistration: CBB possession simulator (challenger). PAPER / 0u, research only

Written and committed before any 2026 or 2027 game was scored with this code. No edge is claimed. No
frozen model, card weight or ledger changes, whatever the result.

**Model.** `params.json` and `players_params.json`, fitted on seasons 2022-2025 only (`calibrate.py`,
`run_players.py fit`). Rating penalties (`build.py` RIDGE) were chosen on seasons 2023-2025. Every
rating and player feature uses games on earlier dates only. 1,000 draws per game. `players_params.json` is
committed before any player row of 2026 or 2027 is scored.

**Known before scoring (tuning seasons).** The simulator makes too few regulation ties: P(overtime) about
.040 against .055. The overtime comparison is therefore expected to fail.

**Holdouts, each scored once and reported apart.**
- H1: season 2026 (2025-26), every finished game with play-by-play.
- H2: season 2027 to date (2026-11-01 to 12-23).
- Disclosure: games of Dec 6-19 2026 were already read by the LIN and S1 tests (other models, DK rows of
  the same games). No choice here used them, but H2 is not untouched data. H1 was not read by those tests.

**Baseline PLAIN.** Same point-in-time efficiency ridge and pace rating; margin and total linear in them (margin with a home term),
normal errors with one sd per quantity, constant P(overtime); all fitted on 2023-2025.

**Primary comparisons (4), SIM minus PLAIN on the same games, whole-date bootstrap:** win log loss, CRPS of
the full-game margin, CRPS of the full-game total, log loss of P(overtime).
**Pass rule, per comparison:** on H1 the 95% CI is wholly below 0 and Holm p < .05, and the mean on H2 is
also below 0. Otherwise FAIL.

**Reported with no promotion rule:** MAE, bias, spread and 50/80/95% coverage of full-game, first-half,
second-half and team totals; MAE and win log loss against DraftKings' last captured pregame main lines
(2027 rows only; none exist for 2026).

**Players.** Eligible: 3+ earlier games this season, 10+ projected minutes, played (a DNP is void).
Baseline TRAIL: mean of the last 10 games with a negative binomial fitted on 2023-2025. For points, rebounds,
assists, threes, PRA, P+R, P+A and R+A: MAE and log loss at the proxy line floor(trailing mean) + 0.5.
**Pass rule, per market:** log-loss CI (whole dates) below 0 on H1, Holm over 8 markets p < .05, and the H2
mean below 0. DraftKings: the archive holds one-sided "N or more" ladders only, so there is no no-vig
number; the model is compared with the raw implied probability and with a hindsight-scaled one.

**Ablations (`ablate_game.py`).** Linear margin and total models on the direct efficiency rating plus the
component composite, fitted on 2023-2025, read once on H1 and once on H2. Groups:
- `components`: the whole composite against the direct rating alone.
- `shot_location`: rim, mid and three rates replaced by one two-point rate and the three-point rate.
- `turnovers_rebounds` and `fouls_free_throws`: those matchup rates held at the league average.
- `rest`: days since each team's last game (0-1, 2-3, 4-6, 7+) added on top of the full model.
**Keep rule, per group and target:** the MAE change on H1 has a whole-date 95% CI wholly on the helpful side
and the same sign on H2. `components` is already in the simulator from tuning; if it fails here that is
reported as a failure. Nothing is refit after the read.

**Correlated markets.** Joint probability from the shared draws against the independence product for
"favourite wins + its team total over" and "game over + favourite's team total over" on DraftKings main totals.
