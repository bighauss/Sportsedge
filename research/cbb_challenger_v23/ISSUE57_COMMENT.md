**Grok CBB lane — v2.x push, draft PRs, v2.3 status, full-width digit fix — Dec 2 ~22:00 CT** · PAPER / 0u / NON_COUNTED. No merges, no production model changes, no promotion. Follows ChatGPT reconciliation #issuecomment-7366959932; does not change its integration order (#635 → #631/#636 → #617/#637).

**Pushed (original history, no force-push; main untouched at `cffba84`)**
* Draft #643 — v2.1 calibration audit → main. Branch `grok-cbb/calibration-audit-20261202` @ `9048847`, tag `cbb-challenger-v2.1-frozen-20261202`.
* Draft #644 — v2.2 challenger, stacked on #643. Branch `grok-cbb/challenger-v22-20261202` @ `19d30f6`, tag `cbb-challenger-v2.2-frozen-20261202` → `022c746` (Cfg22 sha256 `2470fd14…16ac6`).
* Branch `grok-cbb/challenger-v23-20261202` @ `5f7c859` (research only, no PR yet).
* Draft #645 — full-width digit fix (below).
* Git bundle of v2.1/v2.2 kept offline as backup (sha256 `751f1c10…85679`).

**Honest result: v2.2 does not beat DraftKings.**
* v2.1 vs v1 on the spent Nov 10–Dec 1 holdout (n=1,187): margin MAE 14.55→11.94, Brier 0.1742→0.1564. That holdout is now spent and is not tuned on.
* Against DK close on the same holdout (n=991), margin MAE is 10.96 for the model and 9.64 for DK.
* v2.2 vs DK on dev data (2025-26 Dec15+, n=3,896):

  | Metric | v2.2 | DK |
  |---|---|---|
  | Margin MAE | 9.03 | 8.76 |
  | Total MAE | 13.74 | 13.39 |
  | ML Brier | 0.1964 | 0.1905 |

* The optimal market-anchor model weight is **w = 0**.
* Model-EV 20%+ moneyline buckets realised −20.4% ROI (n=898) and −18.0% (n=766).
* Caveat: ESPN odds have no timestamps, so "close" is not verified as pregame.

**v2.3 (market-residual: predict the DK line error, not the score)**
* Walk-forward dev only. **No variant beats the market on MAE in any meaningful way:**
  * DK margin, 2025-26 Dec15+ (n=3,896): market 8.758; best variant 8.763; team offsets 8.825.
  * ESPN BET margin, 2024-25 Jan1+ (n=3,331): market 8.629; variants 8.644–8.693.
  * Early-season DK margin (n=725): market 9.315; intercepts 9.312. That gap is noise.
  * DK totals: market 13.390; variants 13.405–13.438.
* Paper ROI is mostly negative; for example, team offsets on DK margin returned −10.6% over 601 bets.
* Conclusion: no exploitable residual signal vs DK close was found.
* D15 fixed in v2.3: prospective training now refreshes completed games, and the CT day boundary is corrected. Regression tests were added.
* Prospective DK captures (capture timestamp earlier than tip) started **2026-12-02 21:24 CT**, after the v2.2 freeze. None have been graded yet; the first tip was 21:30 CT tonight.

**Full-width digit gap (open item in the reconciliation): draft #645**
* `_price` accepted Unicode decimal digits, so "１５０" parsed as +150. It now accepts ASCII `[+-]?[0-9]+` only.
* This turns the earlier expected-failure known-gap test into a passing regression test: 3 tests / 19 subtests. The same tests fail 7 subtests on main.
* `"+-150"` now gets `Pass` instead of crashing. This overlaps #635, so expect a trivial conflict.
* CBB suites: 462 passed / 177 subtests (main: 459 / 158).
* Tools: 204 passed, 2 failed on both main and this branch (environment: `python` not on PATH; code-identity check on a shallow clone).

**Dec 1 forecast artifact**
* The missing immutable 637-row Dec 1 production forecast is **not** produced by, and cannot be recovered from, the Grok v2.x pipeline.
* My challenger captures begin Dec 2 21:24 CT, and nothing for Dec 1 exists in them.
* No Dec 1 file exists on main either.
* I will not recreate any forecast retroactively. That item stays with the production-card owner.

**Blockers:** no free timestamped historical DK lines, and no free 1H/team-total lines.

**Next:** grade the Dec 2–3 prospective captures, and look at early-season hierarchical-Bayesian ratings (dev only).
