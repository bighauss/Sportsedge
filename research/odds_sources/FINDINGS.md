# Historical odds sources - findings and verdicts (tested 2026-12-02 America/Chicago)

PAPER / 0u / NON_COUNTED research. Production models untouched; the spent CBB
holdout (2026-11-10..2026-12-01) is excluded at load time and was never used.
All numbers come from `reports/coverage_all.csv`, `reports/crosscheck_all.csv`
and `reports/jdsb123_coverage.md` (re-generate with the commands in README.md).

## 1. Closing-line trust classification (with evidence)

| class | sources | evidence |
|---|---|---|
| verified_pregame_timestamp | PropLine props (closing_at < commence) | own quote timestamp per price |
| snapshot_pre_commence | JDSB123 (CBB), TheOddsGap week, archangel line_history (consensus only) | quote time < commence on 100% of rows; JDSB median lead 4.4-5 min, p90 5 min |
| asserted_close_untimed | ESPN core odds, odds-api.io sample, archangel bookmaker_odds `close`, nflverse, SBRO, cviax, spreadspoke, BetMGM NFL, minmaxxxer | the publisher calls it a close; there is no timestamp |
| archived_final_untimed | archangel `last_listed`, beckettrj (SBR "current"), BetMGM NBA | last value shown; may be stale |

**No free source gives a VERIFIED DraftKings closing line.** The closest is
JDSB123: a DK snapshot taken about 5 min before tip, independent of ESPN.

## 2. ESPN cross-check (ESPN is the reference, not ground truth)

| comparison | market | games | line exact | line MAD | price exact (same line) |
|---|---|---:|---:|---:|---:|
| CBB ESPN DK close vs JDSB DK snapshot (2025-26) | spread | 1,431 | 88.8% | 0.13 | n/a (JDSB 2026 has no DK prices) |
| | total | 1,477 | 87.1% | 0.16 | n/a |
| CBB ESPN DK **open** vs JDSB DK snapshot (control) | spread / total | 1,454 / 1,477 | 28.7% / 15.6% | 1.37 / 2.27 | |
| CBB ESPN BET close vs JDSB DK (2024-26) | spread / total | 6,688 / 6,705 | 57.6% / 50.5% | 0.31 / 0.40 | ML implied prob within 1pt: 55.9% of 5,280 |
| NHL ESPN DK close vs TheOddsGap DK last pre-tip snapshot | spread / total / ML | 31 | 100% / 96.8% | 0 / 0.03 | ML price exact 71% |
| NBA ESPN DK close vs TheOddsGap DK | spread / total | 25 | 60% / 52% overall; **100% / 91% when the snapshot is <=15 min pre-tip (n=11)** | | |
| NFL / CFB ESPN DK close vs TheOddsGap DK | spread | 14 / 52 | 57% / 38% | | the sample week's last scans are about 2-3 days before those games, so these are not close comparisons |
| NBA ESPN DK close vs odds-api.io DK close | spread / total / ML | 50 | 92% / 70% | 0.12 / 0.32 | 87% / 80% / 76% |
| NHL ESPN DK close vs odds-api.io DK close | spread / total / ML | 36-37 | 100% / 100% | 0 | 89% / 92% / 92% |
| NFL ESPN BET vs archangel ESPN BET (open and close) | all | 32-64 | **100%** | 0 | **100%** |
| MLB ESPN DK vs archangel DK (open and close) | all | 24 | **100%** | 0 | **100%** |
| NFL ESPN DK close vs nflverse (unattributed) | spread / total | 13 | 92% / 77% | | |
| NBA ESPN DK close vs BetMGM (Yahoo) | spread / total | 51 | 88% / 59% | | |
| NBA / NHL ESPN DK close vs minmaxxxer consensus | spread | 91 / 80 | 82% / 94% | | consensus, never DK |

Conclusions:
* **archangel0x01 NFL/MLB is ESPN-derived.** It matches exactly, prices
  included, and it carries ESPN's price-in-line defect: 4,170 spread rows and
  3,934 total rows were rejected for that. It is **not** an independent
  evaluation source.
* **JDSB123 is independent of ESPN, and the two agree on DK.** About 89% of
  lines match exactly, versus 16-29% against the ESPN *open*. That supports
  ESPN's "close" being a near-tip line, and JDSB being a near-tip DK snapshot.
  The remaining ~11% mostly differ by 1 point, which fits late moves after the
  snapshot.
* **odds-api.io and TheOddsGap's near-tip snapshots agree with ESPN DK.** NBA
  and NHL lines match 92-100%, which corroborates ESPN DK "close" in those sports.
* **New ESPN defect.** NFL 2023 provider-58 ("ESPN BET", which did not exist
  until Nov 2023) close blocks hold American prices in the pointSpread and
  total fields. The adapter now rejects these ("implausible spread line",
  "non-positive total line"). "ESPN BET" rows before Nov 2023 are relabelled
  legacy data and should be treated as provenance-unknown.

## 3. JDSB123 college odds repo - true usable coverage

The "2.3M rows / 26 books" figure is this audit's **normalized long-format row
count** (2,326,610 rows, one per priced side), not a raw file. The raw files
hold 217,151 (consolidated) + 131,049 (H1 archive) game-book rows over 27,623
events and 26 book keys.

| season (end year) | DK FG spread games | DK FG total | DK FG ML | DK FG priced | DK H1 spread / total (priced) |
|---|---:|---:|---:|---|---|
| 2021 | 2,921 | 2,919 | 2,798 | yes | none |
| 2022 | 4,455 | 4,451 | 4,436 | yes | none |
| 2023 | 5,211 | 5,162 | 5,081 | yes | none |
| 2024 | 5,359 | 5,356 | 5,102 | yes | 5,249 / 5,250 (yes) |
| 2025 | 5,712 | 5,709 | 5,630 | yes | 5,564 / 5,564 (yes) |
| 2026 (to 2026-01-07) | 2,376 | 2,376 | 0 | **no prices** | 2,290 / 2,290 (no prices) |

* DK covers 89-100% of the games JDSB has with any book in each season (2021: 2,921 of 3,267; 2025: 5,712 of 5,738).
* Timestamps: every row has a snapshot time before commence. The median lead is 4.4-5.0 min, and 98.7-100% of rows are within 15 min of tip.
* **Opening lines: none.** There is no line history: 1 snapshot per game+book (at most 2 in the consolidated file).
* **First half: DK 2024-2025 only.** 12 books carry H1 spreads and 11 carry H1 totals.
* **Team totals, 2H and props: none.**
* Team mapping to ESPN ids is 99.3-99.8% for DK games after the alias table. Hartford, St. Francis BKN, St. Francis (PA) and LIU Brooklyn are deliberately left unmapped.
* Licence: none. The data is The Odds API's (paid upstream). Use it for private research only; never commit or redistribute rows.

## 4. Verified for chronological development / independent evaluation

| use | dataset | exact usable coverage |
|---|---|---|
| CBB development (DK, pre-tip, priced) | JDSB123 DK snapshots | seasons 2021-2025: 23,658 FG spread games with prices; H1 2024-2025 (10,813 games) |
| CBB independent evaluation | JDSB123 DK vs ESPN | 2026 lines only (2,376 games, no prices) |
| NBA / NHL DK close check | odds-api.io sample | NBA 954, NHL 915 DK games, 2025-12-09..2026-06-15 (asserted close, untimed) |
| NFL long history (not DK) | nflverse (unattributed close, 1999-2026, prices from 2006) and BetMGM 2021-2025 (1,359 games) | not DK |
| MLB DK | archangel DK 2026 (2,464 games, open + close) | ESPN-derived, so not independent of ESPN |
| Consensus line movement | archangel line_history, `consensus:teamrankings` | NFL 1,399 games 2017-2023; MLB 11,997 games 2018-2023 |
| Props | PropLine | 14 days NFL/MLB, verified pregame timestamps; too short for development |

## 5. Not available free (blockers)

* CBBD /lines needs a free API key, which means a user signup (not done).
  Its web exporter is a JS app, so a browser is needed to verify it.
* SBR (sportsbookreview.com), Covers, OddsPortal and betwatch are blocked by
  ToS and/or robots.txt; SameOdds has current-day data only.
* hoopsapi needs a signup and paid history.
* SBRO's own site returns 404 and survives only through mirrors.
* TheOddsGap's full history is paid. The oliviersportsdata full sets are
  commercial. michaelmallari and SmartStake on HF are gated.
* **CFB: no historical DraftKings source** beyond TheOddsGap's single week.
* **Team totals: no free source** in any sport.
* **First-half lines: CBB DK only for 2024-2025 (JDSB).** There is also an NBA
  2H total from cviax.
* DK closes for NFL before 2023 exist only as ESPN-derived archangel
  `last_listed`.

## CFB update (2026-12-02, model-input pass)
- New source `cfbfastr_cfb_line_odds` (sportsdataverse/cfbfastR-data betting CSV, 1,183,529 raw rows, 2006-2025): 821,187 normalized rows emitted; dropped 155,078 without game_id, 180,463 with no exact side match (never guessed), 102,355 duplicate "Draft Kings"/"DraftKings" alias rows, 799 validator rejects.
- DK CFB 2023/2024/2025: spread 754/811/813 games, ML 719/786/764, total 646/810/811 (raw counts). DK spread/total have **no prices**; DK ML priced.
- Cross-check vs ESPN core (Oct 23-25 2025, 51 games): cfbfastR **ESPN Bet** last-listed = ESPN close **100%** spread & total (opening 88%/85%) -> ESPN-derived, untimed. ESPN only listed ESPN Bet pregame in 2023-25, so cfbfastR **DK** rows cannot be checked against ESPN; they differ from ESPN Bet (spread equal 37%, total 40%, n≈3.5k), i.e. a distinct feed. Trust: `archived_final_untimed`.
