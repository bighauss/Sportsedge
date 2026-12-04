# PREREGISTRATION — Distribution fidelity + end-to-end ablation (PAPER / 0u / NON_COUNTED)

Status: DRAFT preregistration, written before any data is touched.
Date: 2026-12-03 (CT). Author: Claude (Lane 2 Backtest). Tracks #57 sprint comment of Dec 3, extends #338, #445, #80.
Scope: documentation only. No model, runtime, frozen-file or automation changes. No NFL model edits.

## 0. Hypotheses are hypotheses
The following public claims are NOT SportsEdge results and are not copied as parameters:
- NFL: exact 3-pt final margin frequency — normal approx 5.8%, drive sim 12.5%, observed 15.7% (in the poster's sample).
- CBB: player-minutes model improved minutes accuracy ~14% but gave almost no gain in predicted game scores.
Each is converted below into a falsifiable test on SportsEdge's own data.

## 1. Test A — NFL key-number / discrete margin distribution (extends #338; read-only harness)
Question: does a discrete margin model price integer margins and pushes better than a rounded normal?
Candidates (same games, same pregame inputs, same fit window):
 A0 rounded normal around projected margin (baseline)
 A1 empirical discrete residual PMF (residuals from training seasons only)
 A2 existing drive simulator (#338), unmodified
 A3 variable-drive simulator candidate (only if A2 audit finds a gap)
Primary metric: discrete log score of the realized final margin (held-out). Secondary: Brier on P(|margin| = 3, 7, 10, 14), P(push) at integer spreads/totals, CRPS, margin MAE, calibration of cover/over probabilities, tail coverage.
Splits: chronological. Train earliest seasons -> validation middle -> ONE untouched holdout (latest complete seasons). Era/rules split reported separately (post-2015 extra-point change, post-2022 OT rule for playoffs/regular season as applicable). Regular season and playoffs separated.
Uncertainty: game-cluster bootstrap (>= 2000 resamples), report 95% intervals on differences vs A0.
Decision rule (fixed now): KEEP a candidate only if its paired holdout discrete log-score gain over A0 has a 95% interval excluding 0 AND it does not worsen cover/over calibration. Otherwise REJECT. Missing data = BLOCKED, never imputed.
Integrity checks: probabilities sum to 1 over support; monotone CDF across alternate lines; push mass equals PMF mass at the integer; OT handled identically in model and settlement; no closing lines or postgame facts in fits.

## 2. Test B — CBB minutes-to-score ablation (non-NFL, isolated new files only)
Question: does a better player-minutes forecast improve downstream score and market metrics?
Arms (identical possession/team-score challenger downstream, identical games):
 B0 no-player baseline (team-level pace/efficiency only)
 B1 simple lagged minutes (recent-game average, availability-gated)
 B2 shrinkage/rotation minutes model
 B-oracle realized minutes: DIAGNOSTIC ONLY, never a pregame feature, never promoted.
Report SEPARATELY: (i) minutes MAE by player and by team-minutes allocation; (ii) downstream team-score MAE, margin/total MAE; (iii) priced metrics — log loss and Brier on cover/total/ML probabilities, calibration, coverage.
Priced comparison against matched DraftKings two-way no-vig probabilities only where DK is authenticated; consensus sources are labeled as consensus; if no verified DK, market validation = BLOCKED.
Decision rule: a minutes model is KEEP only if downstream priced log loss improves on paired events with a cluster-bootstrap 95% interval excluding 0. Improved minutes MAE alone is NOT sufficient (this is the whole point of the test).
Data inventory first (Lane 3): which pretip availability/minutes sources exist, free and lawful, with coverage by season and capture time. Postgame backfills must not masquerade as pregame.

## 3. Shared evidence contract (every test)
- Preregister before running; freeze this file's hash in the PR body.
- Publish branch/head SHA, dataset names + hashes, exact test command and result, attempted AND excluded counts, baseline and market comparisons, uncertainty, and KEEP / REJECT / BLOCKED.
- Paired event sets; same events across arms; duplicate odds rows removed; shared market inputs identified.
- Never tune on the final holdout. Any change after seeing holdout results requires a new preregistration and a new holdout.
- Red Team (Lane 4) falsification checklist: normalization, OT vs regulation settlement, push mass, monotonic alternates, dependence/double counting, score support, leakage, cherry-picked samples.
- Everything PAPER / 0u / NON_COUNTED. No stars, flames or promotion from this sprint.

## 4. Order of work (per #57)
1. CBB minutes-to-score ablation (Test B) and NFL key-number audit (Test A).
2. CFB discrete drive/score model (era-specific OT, random pace, shared game script).
3. MLB: inventory inning/PA simulators first; build only the missing component vs fixed-mean baseline.
4. NBA after CBB.

## 5. Reading list
Concepts from Mathletics, The Logic of Sports Betting, The Signal and the Noise, Sharp Sports Betting, Weighing the Odds in Sports Betting, Trading Bases, Fortune's Formula, Thinking in Bets, The Success Equation, Beat the Dealer are translated into tests above (out-of-sample validation, price vs probability, Kelly-style sizing kept separate from edge estimation, expect losing streaks, adapt to market change, pass when edge is unsupported). No full-text access is claimed.

## 6. Not done here
No code run, no data pulled, no results. This document only fixes the questions, arms, metrics and decision rules in advance.
