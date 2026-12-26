# CBB Slow-Track Statistical Challengers — Preregistered Validation Designs (PAPER / 0u)

- **Date**: 2026-12-24 (CT)
- **HQ Issue**: https://github.com/bighauss/Sportsedge/issues/687
- **Status**: **PREREGISTERED DESIGN ONLY — PAPER / 0u — zero families validated.**
- **Scope**: Closes every remaining CBB statistical preregistration gap not already covered by existing on-`main` designs:
  - *Already preregistered on `main` / open PRs*: Pace drift **P1** (`research/cbb_pace_p1/TEST_PLAN.md`), First-Half **C1H** (`research/cbb_first_half/PREREG_cbb_1h.md`), Availability shadow (`docs/research/CBB_AVAILABILITY_SHADOW_PREREG_20261118.md`), Probability calibration **CAL-R1** (`research/cbb_calibration/PREREG_CBB_CALIBRATION_REPAIR.md`), Hasla blend (`research/cbb_hasla/PREREG_CBB_HASLA_BLEND.md`), TT Over away-underdog (`#669`), G2 disagreement shrinkage (`#830`).
  - *Newly preregistered here*: **H2** (Stratified PIT HCA), **E1** (Efficiency Drift, Defect D8), **ML-1** (Moneylines), **TT-2** (Full-Slate Team Totals), **ALT-1** (Alternate Lines), **CP1-V2** (Player Props).

All six challengers inherit the master chronological holdout, DraftKings no-vig benchmark, Brier / log-loss / ECE calibration metrics, game-date cluster-bootstrap CIs, and **Holm-Bonferroni** ($\alpha_{\text{FWER}} = 0.05$ across $M = 8$ CBB families) multiple-testing correction defined in `docs/research/CBB_FINISH_PLAN_AND_VALIDATION_MASTER_20261224.md`.

---

## 1. H2 — Stratified Point-in-Time Home-Court Advantage (Replacing Killed H1)
- **Motivation**: `research/cbb_hca_h1/RESULTS_2026.md` killed H1 (shrunk global out-of-sample HCA): home-margin bias improved only from $-3.301$ to $-1.483$ (outside the $\pm 0.50$ pt gate) and disagreement slope vs DraftKings remained negative ($-0.186$). Buy-game confounding (stronger teams hosting weaker non-conference opponents) biases global HCA upward.
- **Hypothesis & Functional Form**: Estimate out-of-sample PIT HCA stratified by pregame rating-gap decile and conference/non-conference indicator (strictly excluding neutral sites verified by venue registry), using ridge shrinkage toward the prior season's stratified mean:
  $$\text{HCA}_{i,t} = \beta_0 + \beta_1 \mathbb{I}(\text{conf}_i) + \beta_2 \cdot \text{clip}(|\hat{m}^{\text{neutral}}_{i,t}|, 0, 20)$$
  fitted strictly on finals with `tip_utc < freeze_utc`.
- **Chronological Holdout & Gates**: Weekly freezes Nov 24 → end of season; holdout starting Jan 15 ($n \ge 1{,}500$ non-neutral games with DK spread).
- **Pass Criteria**: (1) Holdout home-margin bias within $[-0.50, +0.50]$ pts; (2) Margin MAE strictly beats frozen baseline and improves toward DK close; (3) Log-loss and Brier score improve vs frozen baseline; (4) Disagreement slope vs DK $> 0$ (cluster-bootstrap 95% CI).

---

## 2. E1 — Rolling Efficiency-Drift Challenger (Audit Defect D8)
- **Motivation**: `research/cbb_pace_p1/RESULTS_2026.md` showed that fixing pace drift alone (P1) flipped late-season total bias from $-1.45$ to $+2.63$ pts because league offensive efficiency rises as pace falls in conference play.
- **Hypothesis & Functional Form**: Pair P1's 14-day recent-pace rescale with an analogous 21-day rolling league offensive-efficiency rescale (minimum 30 prior finals, else `NO_MODEL:RECENT_EFF_THIN`):
  $$\text{PPP}_{\text{proj}} = \frac{\text{OFF}_{h} + \text{DEF}_{a} - \text{PPP}_{\text{season}}}{1} \cdot \frac{\text{PPP}_{\text{recent,21d}}}{\text{PPP}_{\text{season}}}$$
  with no tuning of window length on the holdout fold.
- **Chronological Holdout & Gates**: Same chronological split as P1 (holdout Jan 15 → end of season).
- **Pass Criteria**: (1) Total bias within $[-0.75, +0.75]$ pts (eliminating P1's $+2.63$ drift); (2) Total MAE strictly beats both frozen baseline and P1; (3) Over/Under log-loss and Brier score beat frozen baseline vs DraftKings closing total no-vig.

---

## 3. ML-1 — Full-Game Moneyline Calibration & Longshot-Bias Preregistration
- **Motivation**: PR `#617` separates independent model ML probability from market-anchored ML probability, but neither has been calibrated across implied-probability buckets against DraftKings closing moneylines.
- **Hypothesis & Comparators**: Compare four probability streams strictly out-of-sample on all games with two-sided DraftKings ML quotes (same-book/epoch via `#333` guard):
  1. Raw independent normal-margin ML probability ($\Phi(\hat{\mu}_m / \sigma_m)$).
  2. Logistic/Platt-calibrated independent ML probability (fitted chronologically on prior dates only).
  3. Market-anchored ML probability (`cbb_pricing.market_anchored_ml`).
  4. DraftKings closing no-vig ML probability (benchmark).
- **Metrics & Pass Criteria**: Out-of-sample log-loss, Brier score, 10-decile ECE, and favorite/underdog tail calibration ($p < 0.20$ and $p > 0.80$). Any candidate must beat DK closing no-vig log-loss under Holm-Bonferroni correction and show positive cluster-bootstrap flat-1u ROI before promotion.

---

## 4. TT-2 — Full-Slate Team-Total (Over + Under) & Covariance Calibration
- **Motivation**: PR `#669` preregisters a narrow forward test for Team-Total Overs on away underdogs only. Full team-total pricing requires verifying both Over and Under calibration and whether the fixed SD ($\sigma_{\text{TT}} = 17.0 / \sqrt{2}$ or model constant) matches empirical team-score residuals across favorite/underdog and high/low-total regimes.
- **Hypothesis & Functional Form**: Evaluate empirical team-total residual variance and correlation $\rho(\text{Home}, \text{Away})$ strictly on chronological train folds, comparing fixed-SD Normal against chronologically fitted heteroscedastic SD ($\sigma_{\text{TT}}(\hat{\mu}_{\text{TT}})$) and checking consistency with game spread/total implied marginals.
- **Pass Criteria**: Push-adjusted log-loss, Brier score, and ECE strictly beat frozen baseline on both Over and Under sides vs DraftKings team-total closing no-vig ($n \ge 300$ holdout games), with zero sign inversion between implied team totals and game total/spread.

---

## 5. ALT-1 — Alternate Spread & Alternate Total Tail Calibration
- **Motivation**: Fixed Normal SDs (12.5 / 17.0) can severely misprice tail probabilities ($\pm 8$ to $\pm 20$ pts from main line) due to overtime kurtosis and late-game intentional fouling.
- **Hypothesis & Functional Form**: Compare fixed-SD Normal against a Student-$t$ margin/total distribution with degrees of freedom $\nu \in \{5, 7, 10, 15, \infty\}$ selected strictly on the chronological training fold (minimum log-loss), with exact push mass on integer alternate lines and strict monotonicity enforced across adjacent rungs.
- **Chronological Holdout & Gates**: Evaluate on captured DraftKings alternate spread and total ladders (requires private DK rendered-page ladder captures; blocked until captured).
- **Pass Criteria**: Out-of-sample tail log-loss ($|L - L_{\text{main}}| \ge 4$ pts), Brier score, and PIT uniformity strictly beat Normal baseline and DK no-vig under Holm-Bonferroni correction.

---

## 6. CP1-V2 — Player-Prop Tail Calibration, Double-Double Fit & DK Benchmark
- **Motivation**: `research/cbb_audit_20261221/AUDIT_2H_PROPS_SGP.md` (Defect P5) documented that CP1 scoring means run 2–4% low, points PIT is non-uniform (14.6% in the lowest decile), and double-double probabilities are under-predicted; meanwhile DK comparison is `NO_DATA` and grading is `NO_GRADER`.
- **Prerequisites (Hard Gates Before Fit)**:
  1. CP1 P2 (unmatched opponent fail-closed) and P3 (14-day recency gate) merged (implemented in this PR).
  2. Official box-score prop grader built and verified against two independent sources.
  3. Private DraftKings rendered-page CBB player-prop captures archived with UTC timestamps.
- **Hypothesis & Functional Form**: Test zero-inflated / minutes-uncertainty mixture Negative Binomial for points (to cure the 14.6% lowest-decile PIT spike from foul-trouble/blowout minute truncation) and recalibrated shared-factor copula dispersion for double-double/triple-double probabilities, fitted strictly chronologically.
- **Pass Criteria**: Uniform PIT across all 10 deciles (KS $p > 0.05$), scoring-mean bias within $\pm 1.5\%$, double-double Brier score improvement, and out-of-sample log-loss beating DraftKings prop closing no-vig under Holm-Bonferroni correction ($n \ge 500$ graded player-props).
