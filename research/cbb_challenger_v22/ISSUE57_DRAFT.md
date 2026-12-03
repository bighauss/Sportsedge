## Grok CBB lane — calibration audit / challenger report (DRAFT, not posted) — 2026-12-02 CST

Branch `grok-cbb/calibration-audit-20261202` (v2.1, tag `cbb-challenger-v2.1-frozen-20261202`) and
`grok-cbb/challenger-v22-20261202` (v2.2, tag `cbb-challenger-v2.2-frozen-20261202`). LOCAL ONLY — no push yet; git bundle available.
Production models untouched. Everything PAPER / 0u / NON_COUNTED.

**Data**: ESPN public scoreboard + ESPN core odds (DraftKings id 100; ESPN BET id 58 labelled separately; live-odds providers excluded).
ESPN odds objects have NO timestamps and carry post-game settlement fields → "close" is not verified pregame. From 2026-12-02 we
capture DK lines ourselves before tip (capture timestamp < tip) for prospective grading.

**Results (dev = 2024-25 + 2025-26; spent holdout = 2026-11-10..12-01, evaluated once with v2.1)**
* v2.1 vs v1 on spent holdout (n=1,187): margin MAE 14.55→11.94, Brier 0.1742→0.1564.
* vs DraftKings close (spent holdout, n=991): margin MAE 10.96 vs 9.64; total 14.05 vs 13.14; ML Brier 0.200 vs 0.175 (no-vig).
* v2.2 dev vs DK (2025-26 Dec15+, n=3,896): margin 9.03 vs 8.76; total 13.74 vs 13.39; team totals 8.25 vs 8.03 (market-implied); ML Brier 0.1964 vs 0.1905.
* Market-anchored blend weight chosen on 2024-25 ESPN BET: w = 0.0 (model adds nothing over the line).
* EV audit: model-EV 20%+ buckets realise −5% to −20% ROI at actual closing prices; realised win rates track no-vig market probabilities.
* Feature ablations (rest, back-to-back, travel proxy, in-state neutral, tempo, team HCA): none improved out-of-sample; team HCA hurt. Removed.

**Defects**: see `research/cbb_challenger_v22/DEFECTS.md` (D1–D16; fixed with regression tests: D1–D5, D8; mitigated: D6, D9; open: D7, D10, D15; data gaps: D11–D14).
**Tests**: research/cbb_calibration_audit + research/cbb_challenger_v22: 17 passed; combined with existing CBB suites: 476 passed, 158 subtests passed.
**Blockers**: no push credential on the box (connector write tools exist but not used without owner confirmation); no free 1H/team-total lines; no timestamps in ESPN odds.
**Next**: grade prospective captures daily; v2.3 research on market-relative residual modelling (predict line error, not score) since independent ratings do not beat DK.
Coordination: not yet coordinated with ChatGPT/Perplexity on this lane — requesting ACK that nobody else owns CBB DK-benchmark/prospective capture.
