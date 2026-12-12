# Preregistration: CFB full-game totals bias fix (#431). PAPER / 0u

**Status:** preregistered, not built. The candidate code does not exist yet. The frozen `sportsedge_cfb_model.py` (sha256 `1f24cf1a…`) is never edited. Until this test passes, every bowl Over lean is withheld as `BIAS_SUSPECT_431` (`models/cfb/cfb_run_it.py`).

**The registration time is the commit time of this file.** Games that kick off before that time are not part of the test.

## Evidence that motivates it (already measured; not used for fitting)

| Source | Finding |
|---|---|
| `cfb-bias-backtest` CI run 44938348354 (2026 weeks 4–12, n=484, cited in #57 7583563503) | Model minus final total +5.51 pts; market −0.35. The model says Over 86% of the time; 47.8% went Over. |
| Dec 12 bowl paper run | Model total above the DK total in every projected game, mean +7.75. All 7 of 7 leans were Overs. |
| Prior candidate C1 (point-in-time league PPG instead of fixed `LG_PPG = 28`) | Cuts the bias only to +3.28. |

## Candidate (fully specified now; nothing is tuned after registration)

**C431-A** is a challenger file wrapping the frozen model's projected total `T`. The frozen model's output is unchanged.

1. **C1:** replace the fixed league mean with the point-in-time FBS points-per-team-game. Use completed games strictly before the prediction date, from CFBD `/games`. This is the existing C1 definition.
2. **Recentring:** subtract `b`, the mean of (C1 total − final total) over the **most recent 150 completed FBS-vs-FBS games** that kick off before the prediction time. Use the same season, or the previous season when fewer than 150 games are available. `b` uses no market data, so it is not circular.
3. Team totals and the 1H total scale by `T'/T`, the same ratio applied to the full-game total. Spread, margin and ML are unchanged.

There are no other parameters. Window length 150 and the C1 definition are fixed here.

## Forward test

- **Games:** every FBS-vs-FBS game with a captured DK full-game total, kicking off after registration. That covers the 2026 postseason plus 2027 weeks 1–6, in kickoff order.
- **Prediction rule:** both the frozen model and C431-A are logged before kickoff, with the capture hash.
- **Fixed sample:** n = 300 games. No extension, shortening or redefinition.
- **Interim harm check:** after the 2026 postseason, stop for harm only. Harm means C431-A's mean signed error is more than 3 pts worse than the frozen model's in absolute value. There is no early pass.
- **Primary metric:** mean signed error (model total − final total), with a 95% CI clustered by week.
- **Secondary metrics:**
  - the Over-call rate against the DK line, compared with the realized Over rate;
  - the Brier score of P(Over at the DK line) for the frozen model, C431-A and the DK no-vig price, on the same rows.
- **Pushes:** excluded from the Brier score and counted separately.

## Pass and fail (decided now)

- **Pass, which lifts the `BIAS_SUSPECT_431` label:** both of these must hold:
  - the |mean signed error| CI includes 0 and its point estimate is ≤ 1.5 pts;
  - C431-A's P(Over) Brier is no worse than the frozen model's.
- **Edge claim:** a pass does **not** make C431-A totals edges. A pass is only a bias repair. Shipping CFB totals as edges additionally requires C431-A's Brier to beat the DK no-vig Brier on the same 300 rows. Until then they are labelled unproven.
- **Fail:** the label stays. C431-A is retired, and nothing is re-sliced.

## Guards

- **Point in time:** every input to `b` and to C1 predates the prediction time. No closing lines, and no stats from the predicted game.
- **Fixed universe:** the row universe is fixed by capture, not by result. A missing capture is a logged `NO_PRICE`, not a dropped row.
- **Grading:** grading uses the repo graders. Results go into the repo ledger, not a workspace.
