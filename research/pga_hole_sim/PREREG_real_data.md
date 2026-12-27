# Preregistration: PGA walk-forward on real round scores. PAPER / 0u. NOT RUN: no permitted data

Fixed now so that it cannot be shaped by the data. Runs once `DATA_REQUIREMENT.md` is met.

- **Candidate:** `skill.py` + `engine.py` (`pga-hole-sim-c1`), stroke-play events with individual scores.
- **Split by event start:** the first two seasons are history only. Everything after them except the last two
  complete seasons chooses settings from `validate.GRID`. The last two complete seasons are the holdout,
  scored once: `validate --rounds --events --results --tune-from --holdout-from`.
- **Fit rule:** only events that ended before the scored event started.
- **Primary metrics:** log loss of MAKE_CUT, TOP_20 (dead-heat share) and MATCHUP (pairs fixed by hash).
- **Pass (all):** for each primary market the event-bootstrap 95% interval of the difference from `uniform`
  is below zero; the mean difference from `raw` is not above zero; logistic slope 0.85-1.15; |mean p - mean y|
  < 0.02. The three intervals against `uniform` are also reported at 98.3% (Bonferroni).
- **Fail:** anything else, reported as a failure. No second holdout, no change of grid after scoring.
- A pass is a forecasting result against naive baselines. It is **not** evidence against DraftKings; that needs
  separately captured pre-event prices, and stakes stay 0u.
- Known gaps at registration: hole outcome shares are assumed, multi-course events use one course, and
  withdrawal rates are zero unless supplied.

**Amendment 1 (Dec 26, 2026, still no real data seen):** `validate.GRID` no longer offers `form_sd = 0`, because it
understated skill uncertainty on synthetic seasons. Nothing else changes.
