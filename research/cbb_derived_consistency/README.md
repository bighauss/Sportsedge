# CBB derived-market consistency scan (Dec 21 2026): no usable gap. PAPER / 0u

**Question:** does DraftKings price CBB team totals and first halves out of line with its own full-game spread and total?

**Answer on the Dec 21 boards:** not in team totals. First-half totals are **unresolved**: a few sides show a gap, on one day of data. No challenger is being registered yet.

`scan.py` uses only one board's DK numbers. It uses no SportsEdge projection and no game result. The first-half shares (0.4706 total, 0.5566 margin) and first-half SDs are the existing C1H fit, `../cbb_first_half/fit_2025_26.json`.

| Family | Board | Sides | Mean abs gap (pts) | Max | EV > 0 | EV > 2% | EV > 5% |
|---|---|---:|---:|---:|---:|---:|---:|
| FG team totals from FG lines | morning | 184 | 0.18 | 0.49 | 0 | 0 | 0 |
| | afternoon | 140 | 0.19 | 0.58 | 0 | 0 | 0 |
| 1H team totals from 1H lines | morning | 180 | 0.14 | 0.39 | 0 | 0 | 0 |
| | afternoon | 136 | 0.14 | 0.38 | 0 | 0 | 0 |
| 1H total from FG total | morning | 90 | 0.51 | 2.43 | 6 | 4 | 1 |
| | afternoon | 68 | 0.50 | 1.44 | 6 | 2 | 0 |
| 1H spread from FG spread | morning | 90 | 0.38 | 0.93 | 3 | 0 | 0 |
| | afternoon | 68 | 0.40 | 0.84 | 0 | 0 | 0 |

- **Team totals:** 0 of 640 sides clear the vig. The largest gap is about half a point.
- **1H totals:** the average gap is about +0.3 on both boards. After removing that average, sides above +2% fall from 4 to 1 (morning) and 2 to 0 (afternoon). So most of the flags come from our half-share constant, but one morning side (gap 2.43 points before centring) stays above +5%. It could be a DK gap, a capture error or a limit of the constant; one day can't tell.

**Limits**
- It covers one day. The two boards share games, so they are not independent samples.
- The scan compares DK with itself. If DK's main line is wrong, every derived line is wrong with it, and the scan won't see it.
- EV here means "if the main lines are right". Nothing was graded.

**Reopen only if** a later board shows a team-total side above +2%, or 1H-total sides above +2% after recentring on at least three separate days. That would need a preregistered test on settled results at captured DK prices. Closing-line value is not used (owner rule, `docs/ROADMAP_20261213.md`).
