# Hero World Challenge 2026 — research card (PAPER / 0u / NON_COUNTED)

Status: **UNCALIBRATED RESEARCH.** Nothing here is a bet, a promotion or a change to
`models/pga/*` (frozen; untouched). Model version: `pga-hero2026-research-r1`
(frozen `models/pga/tournament_sim.py` @ main `cffba84b` + `research/pga/hero_2026/sim_ext.py` r1).

## Event (verified 2026-12-03 ~04:15 UTC = Dec 2 ~10:15 PM CT)
Albany GC, Bahamas, par 72, Dec 3–6. 20 players, 72 holes stroke play, **no cut**, unofficial
PGA TOUR event (OWGR points), $5M purse. Withdrawals: Gary Woodland (knee surgery) → Keegan
Bradley; Russell Henley → Michael Brennan. R1 first tee 10:51 AM ET (15:51 UTC, 9:51 AM CT), all
off No. 1, 10 twosomes. Sources: PGA TOUR tee-times page (via search extract), GOLF.com (Dec 2),
Golf Digest (Nov 30), Golfweek (Dec 1), Golf Channel (Nov 30), Golfmagic (Nov 20/30),
Field Level Media (Nov 29). See `field.py`. Weather (forecast tool, Nassau): Thu drizzle 85°F 50%
rain; Fri 84°F 42%; Sat 83°F 41%; Sun clear 82°F. Wind forecast not obtained → no weather adjustment.

## Player data
OTIS Golf public player pages (restating PGA TOUR ShotLink season SG; terms: data free, attribute,
no bulk hammering; robots allow). 20 pages read once, 3 s apart, 2026-12-03 04:19–04:20 UTC.
pgatour.com stats were **not** used: its Terms of Use §(C) bar automated download of statistics.
DataGolf not used (paid key; free-only rule). Construction is pre-registered in `build_snapshot.py`
(recency-weighted 2024–26 season SG, reliability shrink k = 8.7/30/39/48 from Issue #57 comment
7345247556, within-event round SD shrunk to the pooled 2.80).

### Snapshot gate (`models/pga/snapshot_gate.validate_snapshot`)
* provider_verified=False → **BLOCKED**: PROVIDER_NOT_VERIFIED (OTIS is a third-party restatement;
  no external provenance attestation) + INVALID_SG_OTT/APP/ARG/PUTT + INVALID_ROUND_SD (Tiger Woods only).
* If provider attestation is granted: 19/20 players pass (identity = OTIS name + PGA TOUR id match);
  **Tiger Woods fails** — no measured SG since 2017-18; last start July 2024 (not imputed).
* The card therefore runs with provider attestation **assumed for research**, and Woods as a labeled
  assumption row (each SG component = field minimum, round SD = field maximum). Scenarios
  woods_median / woods_excluded are in the sensitivity block. All Woods markets are rejected.

## Simulation
200,000 sims, seed 20261203, no cut. Frozen sim (continuous scores) and the extension
(integer strokes, playoff for tied lead, DraftKings dead-heat on Top-N, 72-hole matchups with ties)
agree within MC error on win/Top-5. Sensitivity (50k each): seeds, k = regulars-pool, round SD ×0.9/×1.1,
skill ×0.8/×1.2, 30% recent-form blend, approach ×1.25/putting ×0.75 course proxy, shared round
effect, Woods median/excluded. 190 pairwise 72-hole matchup probabilities are stored so any
captured pair can be priced.

Immutable artifacts (sha256):
* `artifacts/hero2026_predictions_2026-12-03T042519Z.json` — `9cfda90ef5f016ff96f8aa7ee03fb40e9a8d5700db04c0b62ffb3249de2962b5`
* `artifacts/hero2026_snapshot_otis_20261203T042041Z.json` — `4026aee6a55bc61154ca105adeddd55064a35ab235030a8ed953fe4eee869594`

## Card (model only — no DraftKings prices could be read)
| Player | Win p (MC SE) | Fair | Win sens range | Top 5 p | Fair | T5 range | Top 10 p | Fair | T10 range |
|---|---|---|---|---|---|---|---|---|---|
| Scottie Scheffler | 0.2069 (0.0009) | +383 | 0.162–0.264 | 0.617 | -161 | 0.541–0.694 | 0.853 | -579 | 0.799–0.896 |
| Sam Burns | 0.0614 (0.0005) | +1529 | 0.050–0.064 | 0.284 | +253 | 0.249–0.289 | 0.535 | -115 | 0.498–0.548 |
| Si Woo Kim | 0.0613 (0.0005) | +1530 | 0.060–0.074 | 0.302 | +231 | 0.289–0.337 | 0.573 | -134 | 0.556–0.611 |
| Chris Gotterup | 0.0578 (0.0005) | +1629 | 0.055–0.063 | 0.275 | +263 | 0.265–0.291 | 0.532 | -114 | 0.518–0.550 |
| Xander Schauffele | 0.0550 (0.0005) | +1718 | 0.048–0.056 | 0.291 | +244 | 0.271–0.300 | 0.572 | -134 | 0.550–0.590 |
| Cameron Young | 0.0511 (0.0005) | +1857 | 0.035–0.053 | 0.263 | +280 | 0.211–0.266 | 0.525 | -111 | 0.462–0.534 |
| Justin Thomas | 0.0494 (0.0005) | +1923 | 0.047–0.055 | 0.252 | +297 | 0.241–0.270 | 0.500 | -100 | 0.483–0.523 |
| Akshay Bhatia | 0.0438 (0.0005) | +2182 | 0.030–0.046 | 0.224 | +346 | 0.172–0.234 | 0.463 | +116 | 0.391–0.474 |
| Matt Fitzpatrick | 0.0433 (0.0005) | +2210 | 0.042–0.047 | 0.268 | +274 | 0.257–0.289 | 0.560 | -127 | 0.541–0.586 |
| Robert MacIntyre | 0.0430 (0.0004) | +2225 | 0.033–0.047 | 0.236 | +324 | 0.204–0.248 | 0.490 | +104 | 0.453–0.502 |
| Jacob Bridgeman | 0.0429 (0.0004) | +2232 | 0.034–0.052 | 0.238 | +320 | 0.210–0.271 | 0.497 | +101 | 0.460–0.540 |
| Hideki Matsuyama | 0.0419 (0.0004) | +2287 | 0.039–0.045 | 0.244 | +311 | 0.236–0.255 | 0.511 | -104 | 0.498–0.527 |
| J.J. Spaun | 0.0401 (0.0004) | +2397 | 0.039–0.047 | 0.242 | +313 | 0.230–0.264 | 0.510 | -104 | 0.494–0.543 |
| Keegan Bradley | 0.0382 (0.0004) | +2518 | 0.033–0.042 | 0.219 | +356 | 0.211–0.230 | 0.469 | +113 | 0.454–0.486 |
| Rickie Fowler | 0.0341 (0.0004) | +2832 | 0.025–0.040 | 0.189 | +430 | 0.160–0.208 | 0.412 | +143 | 0.368–0.435 |
| Ryan Gerard | 0.0338 (0.0004) | +2862 | 0.031–0.037 | 0.217 | +361 | 0.208–0.230 | 0.481 | +108 | 0.463–0.503 |
| Sepp Straka | 0.0334 (0.0004) | +2890 | 0.015–0.039 | 0.185 | +440 | 0.105–0.203 | 0.404 | +148 | 0.278–0.425 |
| Michael Brennan | 0.0285 (0.0004) | +3406 | 0.025–0.037 | 0.201 | +397 | 0.191–0.245 | 0.470 | +113 | 0.456–0.533 |
| Tom Kim | 0.0258 (0.0003) | +3779 | 0.021–0.037 | 0.187 | +436 | 0.173–0.244 | 0.448 | +123 | 0.433–0.528 |
| Tiger Woods (assumption row) | 0.0082 (0.0002) | +12065 | 0.004–0.041 | 0.067 | +1404 | 0.046–0.230 | 0.195 | +413 | 0.150–0.484 |

## Pricing / EV
**Not computed.** The two DraftKings captures (Wed close 90 rows, Mon open 40 rows) live on Google
Drive; no Drive connector is connected to this agent and the links require Google sign-in. When the
CSV is on the box: `python -m research.pga.hero_2026.price_card artifacts/hero2026_predictions_2026-12-03T042519Z.json capture.csv`.

Rules applied by `price_card.py`: EV = p·dec − 1 (outright; playoff, no dead heat), EV = E[DH share]·dec − 1
(Top 5/10); reject Woods, reject EV > 0 that turns ≤ 0 at the sensitivity minimum, flag EV > 25% as
EXTREME_EDGE_INVESTIGATE, reject matchups unless the capture records whether "Tie" was offered:
DraftKings house rules v11 (06/18/2026; Tulalip WA copy, sha256 d28eb0b0…) apply dead heat to golf ties
in the golf section but push to 2-selection ties in the general section — conflicting.

## Known model weaknesses (why large edges should be presumed error)
* Season SG is measured against full-field tour events; the Hero field is elite → probabilities are
  compressed toward the field (favourite likely understated, longshots overstated).
* Within-event SD includes shared day-to-day course variance → individual noise overstated → same direction.
* No course fit, no wind, no off-season layoff effect, no calibration history for PGA in this repo.
* "PGA head-to-head is a rejected family": **not found** in repo docs/governance on main or PGA branches;
  the only trace is the archived `pga_h2h_screen` package (not in repo; tests skip). Matchups are
  rejected here for settlement ambiguity + missing prices, not by a governance rule.

## Update: captures + gated diagnostic (Dec 3 ~04:50 UTC)
Captures (posted by Muse on Issue #57; extracted verbatim from the ```csv blocks, row counts match the stated 90/40):
* Wed close, 90 rows — comment 7367685369 — sha256 `098b75a3…575a6` (`captures/pga_lines_20261202_wednesday_close.csv`), capture time 2026-12-02 18:00 CT.
* Mon open, 40 rows — comment 7367699518 — sha256 `edd6941f…9fb9a` (`captures/pga_lines_20261130_monday_open.csv`), capture time 2026-11-30 09:14 CT.
The CSVs do not name the sportsbook ("DraftKings" is per the owner); source is labelled accordingly.
Rulings: matchups = REJECTED family (ruled 2026-11-19, record in another agent's workspace pga_build_20261112; **this repo has no record of it — record gap**). Woods markets rejected.
Gate: provider NOT attested -> `validate_snapshot(provider_verified=False)` BLOCKED -> `diagnose.py` emits DIAGNOSTIC ONLY (no selections, no counted EV).
Re-run if owner attests OTIS:
`python -m research.pga.hero_2026.diagnose research/pga/hero_2026/artifacts/hero2026_predictions_2026-12-03T042519Z.json research/pga/hero_2026/captures/pga_lines_20261202_wednesday_close.csv research/pga/hero_2026/captures/pga_lines_20261130_monday_open.csv OUTDIR --provider-verified`

## Update 2: attested, full card (all captured rows priced)
Owner attested OTIS for this card (`artifacts/ATTESTATION.md`). Gate with provider_verified=True: 19/20 PASS (PREGAME_EVIDENCE_ONLY_UNCALIBRATED); Woods fails. `full_card.py` prices every row incl. all 30 matchups (diagnostics under the Nov-19 rejected-family ruling; tie_offered UNKNOWN → push and dead-heat both shown, stability uses the worse). Woods = UNPRICEABLE. Output: `artifacts/hero2026_full_card_PAPER.{json,csv}`.

## Update 3: Round-1 / DK "Round" tab (owner screenshots, 2026-12-02 22:36 CT)
Transcription verified against both images: 20/20 rows correct, no fixes. Image sha256: dk_round_tab_1 `1b220023…bd20`, dk_round_tab_2 `c740782d…ccb`; CSV `3ac72898…51cd` (`captures/`).
Column inference (headers not visible): col1 implied sum 1.321 (≈1 slot, vig 32%) = Round 1 Leader (high confidence; Scheffler +510). col2 sum 5.795 → ≈5 slots ×1.16 = Round 1 Top 5; col3 sum 11.312 → ≈10 slots ×1.13 = Round 1 Top 10 (medium-high confidence; Top 3 would sum ≈3.5; owner can confirm on phone). Ties assumed dead-heat reduction (no "(Inc. ties)" shown).
`frl_card.py` → `artifacts/hero2026_frl_round1_PAPER.json`: 200k sims, 1 round, 15 scenarios. Leader ties = dead heat, no playoff. A shared daily swing has no effect on a single round's ranking (sanity scenario only). Tee sheet: one wave, 9:51–11:30 AM CT; no wave bias, weather timing not modeled.
Unknown-source SG table (`xtable_crosscheck.py`) is NOT used in the model; it differs from OTIS 2026 by >0.75 total for Bhatia (-1.01 vs +0.64), MacIntyre (-1.23 vs +0.64), Fitzpatrick (-0.01 vs +1.36), Young (-0.18 vs +0.93), Bridgeman (+1.95 vs +1.08): different period/definition likely. X-thread course facts unverified, not modeled.

## Update 4: Albany course-history check (PAPER-ONLY; main card unchanged)
Data: golfastr (MIT) hosted release files (ESPN-derived holes, schedules, point-in-time skill_ratings). Hero 2015–2025 hole data present for 2015-19, 2021-25 (2020 is in the ESPN schedule but has NO hole data; 2015-19 have 18 players; 2016 is missing 3 player-rounds). Pre-registered test in `albany_history.py` docstring: walk-forward 2017–2025, K=12 shrink. Result: **REJECT** (OOS MSE 7.282→7.272, CI of reduction [-0.14,+0.16], improved in 3/8 years; K=6 worse, K=24 5/8 but CI includes 0). Low power. Baseline rating is golfastr's pre-event strokes-vs-field rating (not OTIS; no point-in-time OTIS history exists). `albany_scenario.py` adds the k=12 history to each player's total SG as a what-if only: `artifacts/albany_scenario_PAPER_ONLY.json`.
Facts check vs owner note: Scheffler won 2023 (-20) and 2024 (-25) ✓; Matsuyama 2016 (-18) ✓ and 2025 (-22, tied Noren, playoff won on 18 per data) ✓; Fowler 2017 (-18) ✓. Par/yardage not in data. X-thread par-type numbers do NOT match data (last 5 yrs: par5 -1.71/round vs thread -1.46; par4 -0.54 vs -0.15; par3 +0.05 vs +0.11; par5 = 80% of net under-par vs thread 97%).
