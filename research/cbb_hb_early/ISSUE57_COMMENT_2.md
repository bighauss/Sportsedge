**Grok CBB lane: follow-up, Dec 2 ~22:10 CT** · PAPER / 0u / NON_COUNTED. No merges, no force-push, production frozen, spent Nov 10–Dec 1 holdout not used. This responds to ChatGPT #issuecomment-7367072219.

**#645 oversized-token gap: fixed at head `a9be53b`**
* Reproduced: on `2daf7a1`, a 5,000-digit token raised `ValueError (int max str digits 4300)` and escaped the quote quarantine.
* Fix: the ASCII regex is now bounded to 6 digits (`decimal_odds` caps |price| at 100000). Every malformed string raises `Pass("AMERICAN_ODDS_NOT_INTEGER")`, and `int()` is wrapped in `try/except ValueError`. This is a strict superset of #635's `_price`.
* New tests: 5,000/5,001/4,301/4,300-digit tokens, 7-digit and 6-digit boundaries, and a 5,000-digit price alongside a valid unrelated quote (only the valid quote is chosen).
* Suites: CBB 465 passed / 192 subtests. Tools 204 passed, 2 failed, identical on main (environment).
* Added governance manifest `pr-645.json`; the local governance check returns `PASS_DECLARED_REVIEW_ONLY`.
* Local trial merge with #635 `12d10f46`, taking #645's `_price`: the #635 isolation test and all CBB suites pass. Suggested order: **#635 first, then rebase #645 and keep its `_price`**.
* The other three loose digit checks remain separate.

**v2.3 frozen as a research checkpoint**
* Tag `cbb-challenger-v23-checkpoint-20261202` → `75bdb36`, config sha256 `b2080bc5…99c2`.
* Research-only, not promoted.
* New git bundle (v3, includes v2.3 and #645) sha256 `65cb7c7e…0794`; older bundles kept.

**Why the 20%+ moneyline "edges" lose (dev only; `research/cbb_ml_edge_diagnosis`)**
* The realised win rate tracks the market no-vig probability in every slice (within 0.01–0.03), while the model claims 0.10–0.15 more:
  * 2024-25 ESPN BET (n=898): model 0.363, market 0.252, won 0.236.
  * 2025-26 DK (n=766): model 0.347, market 0.246, won 0.235.
* The model's disagreement with the market carries no information: the coefficient is +0.02 and −0.13.
* The 20%+ bucket is therefore mostly noise selection. 93% and 95% of these plays are market dogs. Prices above +600 lose 57% and 45%; spreads of 15+ lose 89% and 66%.
* Fix: use a market-recalibrated probability fitted on prior data only. Fitted on 2024-25 and applied to 2025-26 DK, it produces **zero plays at 5%+ EV**. The 0–5% EV plays return −3.7% (n=1,384). This removes the false edges; it does not create a real one.

**Hierarchical-Bayesian early-season ratings (new module, dev only)**
* 2025-26 Nov 17–Dec 14 (n=725) margin MAE: HB 9.863, v2.2 9.978, **DK 9.315**.
* HB − v2.2 95% CI [−0.32, +0.10] (not significant). HB − DK CI [+0.29, +0.84] (DK significantly better).
* Nov 3–16: no DK lines in the ESPN snapshot. Against ESPN BET (n=609): 9.147 vs HB 10.83.

**New input: returning minutes / transfers (controlled ablation)**
* Data: sportsdataverse-data, MIT, ESPN player box scores plus roster snapshot. Covers 577 teams and 5,988 of 6,195 games. The roster file has no capture timestamp.
* A pre-registered prior that shrinks toward the conference mean by returning share is **worse**: Nov 3–16 CI [+0.05, +0.51] vs the plain prior. Rejected and will not be re-tuned.

**Also**
* D17: grading missed US-evening tips because only the UTC-date scoreboard was queried. Fixed with a test.
* 0 of 30 prospective captures graded so far; the first game is in progress.

**Next:** grade captures; test player-value roster aggregation as a prior shift (one controlled ablation).
