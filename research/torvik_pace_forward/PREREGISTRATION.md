# Preregistration — CBB pace shrinkage (k=3) on the operative Torvik → CBB-model pipeline, FORWARD window

Written and committed 2026-12-05 ~13:00 UTC, before any game in the window tipped (first tip 17:00 UTC)
and before any priced or graded output was produced. PAPER / 0u / NON_COUNTED. Owner GO: pace
shrinkage retest (#57 c7437746633 queue; parallel work order Dec 5). Adoption is NOT authorised by this test.

## Why forward only
Torvik's as-of archive (`barttorvik.com/timemachine/team_results/YYYYMMDD_team_results.json.gz`)
returned HTTP 410 Gone on 2026-12-05. Today's ratings applied to past games would leak outcomes into
the ratings, so no historical window is valid. The window is forward-only.

## Frozen inputs
- Ratings: `https://barttorvik.com/2027_team_results.csv`, fetched once per slate date BEFORE that
  date's first ESPN tip time; exact bytes, SHA-256, UTC fetch time and HTTP Last-Modified recorded.
  A snapshot fetched after first tip voids that date (all its games excluded, counted in the denominator).
- games = W + L parsed from the snapshot's `record` column.
- Market: Rocky's DK **morning** capture for that date (`cbb_lines_YYYYMMDD_morning.csv`, Drive), FULL-GAME
  TOTAL rows, two-sided, POWER_V1 no-vig from frozen `engine/sportsedge_v5.py`. Pricing-exclusion teams
  are priced for measurement but flagged and excluded from ROI.
- Results: ESPN MBB scoreboard finals (site.api.espn.com), games with status FINAL only.

## Arms (model code is the frozen `models/cbb/sportsedge_cbb_model.py`, called read-only)
- A (current): `project_game` on the snapshot teams as loaded; probability = `model_prob(proj,"total",side,line)`.
- B (shrunk): identical except each team's `adjt` is replaced by `(games*adjt + 3*67.5)/(games+3)`.
  k = 3 (frozen from research/go_20261205), league tempo 67.5 = the model's `LEAGUE["tempo"]`. Nothing else differs.
- M (market): no-vig over probability at the same line.

## Metrics and decision rule
- Primary: Brier score on over/under outcome at the morning line (pushes dropped, counted).
- Secondary: total MAE vs final; flat-1u ROI on +EV side at captured prices; ECE (5 bins).
- Inference: paired differences, date-clustered bootstrap, 2000 reps, seed 20261205, ≥5 dates required.
- Family: k = 2 comparisons (B vs A, B vs M), one-sided α = 0.05/2 = 0.025 each.
- **Checkpoint 1:** first date on which ≥ 20 slate dates and ≥ 300 graded games are reached.
- **KEEP-candidate** only if at checkpoint B's Brier is lower than BOTH A and M with the one-sided 97.5% CI
  upper bound of (B − A) < 0 AND of (B − M) < 0. Then owner review; still not adoption until a second window.
- **KILL** at checkpoint if (B − M) CI lower bound > 0 (market clearly better), or if (B − A) point estimate ≥ 0.
  Otherwise continue to checkpoint 2 (≥ 40 dates / ≥ 600 games) and apply the same rule; then stop either way.
- No parameter, feed, line source or population change mid-window. Any deviation is logged in this folder
  with a date, and voids results from that date onward unless the owner approves in writing on #57.

## Denominator
Every ESPN D-I game on each slate date is listed; each is either graded or carries one reason:
NO_DK_TOTAL, NAME_UNMATCHED, SNAPSHOT_AFTER_TIP, NOT_FINAL, PUSH, TEAM_NOT_IN_TORVIK.

## AMENDMENT 1 — 2026-12-05 12:57 UTC (commit f31db0f), before first tip (17:00 UTC) and before ANY priced or graded output
**Reason:** the original text named `models/cbb/sportsedge_cbb_model.py` as the operative model. That is wrong.
The operative chain is Rocky's consumer r1 (Drive `1_WDaO1qRt4QQ9UQrVYPG5N2ilAvCxV4n`,
`sportsedge_cbb_torvik_consumer_r1.py`) feeding `engine/sportsedge_v5.py`. Fed Torvik's `team_results.csv`,
the repo model also silently halves efficiency gaps because the four-factor columns are absent. No game had
started, and no output of either version had been produced, when this amendment was written.
**Arms now (supersede "Arms" above):**
- A: consumer r1 projection (additive efficiencies, poss = mean of the two `adjt`, lg_off = table mean `adjoe`,
  home court V1_OPERATIVE 3.260655725219634 unless ESPN neutral) → v5 `simulate("CBB", hp, ap, seed_of("CBB|home|away"), N_SIM)`
  → `cond(wl(diff(S,"CBB","TOTAL",line)))`.
- B: identical, with each team's `adjt` replaced by `(games*adjt + 3*67.5)/(games+3)` before the projection.
Everything else (inputs, metrics, α, checkpoints, kill rule, denominator) is unchanged.
Code: `research/torvik_pace_forward/operative.py`, `forward.py`.
