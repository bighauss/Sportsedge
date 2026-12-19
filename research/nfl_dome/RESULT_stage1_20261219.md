# DOME ablation, Stage 1: result (PAPER / 0u)

Run exactly as preregistered (`PREREG_dome.md`, commit 8cb756be) on nflverse `games.csv`, 2023–2025: 855 games over 66 weeks, 276 of them indoor.

- **Fitted dome coefficient:** +1.36 pts per team score (about +2.7 per game total). This has the same sign as the owner-supplied FantasyPoints chart (+4.1%).
- **Total MAE:** A (R2) 10.375 · B (R2 + dome) 10.405 · closing total 10.120.
- **Margin MAE:** unchanged (10.327 for both).
- **Paired total gain (A − B):** −0.030, 95% CI [−0.103, +0.039]. On indoor games only: −0.150.

**RESULT: FAIL → REJECTED.** The indoor scoring lift is real in sample, but R2's team effects already absorb it, so an explicit term makes out-of-sample totals slightly worse. No variants were tried.
