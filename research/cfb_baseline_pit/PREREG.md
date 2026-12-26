# Preregistration: CFB-B1 point-in-time league scoring baseline (component only). PAPER / 0u

**Status:** committed **before** the 2026 hold-out is scored; registration time = this file's
commit time. Scored once by `b1.py score`. Research only: the frozen `sportsedge_cfb_model.py`,
C431-A (`research/cfb_bias`, the owner-approved paper replacement, forward n = 300) and every card,
ledger and weight are untouched. CFB card model weight stays 0. No edge is claimed.

## Candidate
`LG = mean points per team of completed FBS-vs-FBS games that kicked off before the prediction`,
replacing the fixed `LG_PPG = 28.0`. Window chosen from {last 14, 21, 28, 35 days, season to date}
(fallbacks: season to date when the window has < 100 games, then the previous season's regular-
season mean from a file whose rows all precede the prediction, else refuse; never 28).

Selection on fit seasons **2023–2025** only (weeks 4–12, prediction = first kickoff of the week,
1,474 games, 27 week clusters), by the smallest mean squared weekly error of `2·LG` against the
week's mean realised total. Weekly MSE: 14 d 9.19 · 21 d 9.41 · 28 d 8.44 · 35 d 7.54 · **season to
date 7.19** (fixed 28: 11.55). **Selected: season to date.** Fit-season bias of `2·LG − actual`:
B1 −0.54 [−1.53, +0.44]; fixed 28 +2.59 [+1.75, +3.45].
params sha256: `e6de2ff85bfc8395844d8f2eeef66002b958396b25b618776bd88464058b8552`
Code `b1.py` sha256 at registration: `f509be41f589d213849654e1fde92ec2d517f61b5e549d6aba72158ff1bc4af0`.

Difference from C1 inside C431-A: C1 averages **all** completed games (FBS-vs-FCS blowouts
included). B1 counts FBS-vs-FBS only. That may be why C1 cut the full-model bias only to +3.28.

## Scope (stated before scoring)
This is the **baseline component only**. Full B1 projections need point-in-time CFBD
`/stats/season/advanced` (endWeek = W − 1) per week. None is on disk, and CFBD calls are barred
until 2027-01-01 (shared pool below the floor). So full-model scoring is **NO_DATA**. The test
measures how much of the realised total the baseline term `2·LG` misses, for fixed 28 vs B1. The
matchup terms are deviations from league means, so they are roughly mean-zero, but their
contribution to the full model's +5.5 bias is not measured here.

Disclosure: 2026 season-level realised scoring (weeks 4–12, 25.83 points per team) was already
reported in `research/college_recal/RESULTS.md`. The 2026 hold-out is therefore not blind to the
level. The window choice above used 2023–2025 only.

## Hold-out and rule
- Season 2026, regular season weeks 4–12, FBS-vs-FBS completed games, `bench/games_2026.json`
  sha256 `50e209a3709962508d035906d820adc34893caf39001364adc7bafbe848f3861` (CFBD capture already on
  disk; no new call). Previous season `games_2025.json` for the fallback.
- Reads (week-clustered bootstrap, 10,000, seed 20261226): bias `2·LG − actual` for B1 and fixed;
  paired `B1 − fixed`; DK total − actual on the same games (`bench/lines_2026.json`, aggregate only).
- **PASS (component)** iff the B1 bias 95% CI contains 0 **and** |B1 bias| < |fixed bias| with the
  fixed bias CI excluding 0. Otherwise FAIL. A PASS says only that the baseline term is unbiased
  point in time. It does not validate the full model and does not touch C431-A.
