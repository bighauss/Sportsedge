# CFB challenger on verified timestamped lines — BLOCKED (no data), Dec 2 2026

The brief: build a CFB challenger and develop it ONLY on verified, timestamped lines (cfbfastR's archive is untimed and
is not a verified close).

What exists (odds-registry coverage, `research/odds_sources` on #647):
| source | timestamped? | CFB coverage |
|---|---|---|
| cfbfastR line odds (CFBD-derived) | no (archived_final_untimed / opening) | 1,548 games 2006-2026 |
| CFBD `/lines` API | no quote timestamps (provider spread/spreadOpen/overUnder only) | all FBS |
| ESPN core odds | no (asserted close) | 52 games |
| TheOddsGap sample week | YES (pre-commence scans) | **68 games**, Oct 20-31 2026, DK + 10 books |
| PropLine props | YES | NFL/MLB only, no CFB |

68 games cannot power any test: the standard error of a cover rate on 68 bets is about 6 percentage points, so even a
true 55% edge is indistinguishable from 50%. No challenger was fitted or tuned on the untimed archive.

Unblock: forward capture of DraftKings CFB featured lines (spreads/totals/h2h, 3 credits per call for ALL games;
~270 credits per season at 6 calls/week) and props, per `research/proj_capture/DK_PROP_CAPTURE_DESIGN.md`. Owner OK on
`ODDS_API_KEY` quota is required. After about 4-6 weeks of captures (~300 games) a pre-registered CFB test becomes
possible; the full 2027 season (~750 lined games x 2 snapshots) is the realistic development set.
