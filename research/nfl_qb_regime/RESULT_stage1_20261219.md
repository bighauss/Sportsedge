# QBR-17 Stage 1 screen: result (PAPER / 0u)

Run exactly as preregistered (`PREREG_qb_regime.md`, commit eec54031) on public nflverse `games.csv` (sha256 fdf196ad…).

- **Sample:** 855 games over 66 weeks (2023–2025). `qb_alt` was set in 465 games (either side).
- **Fitted `qb_alt` coefficients (mean over refits):** own −1.42 pts, opponent +1.04 pts.
- **Margin MAE:** R2 10.327 · QBR-17 10.302 · closing spread 9.786.
- **Paired gain (R2 − QBR-17):** +0.025, 95% week-clustered CI [−0.037, +0.089].

**RESULT: FAIL.** QBR-17 is **REJECTED** for this season, and Stage 2 is not run.

As preregistered, no further variant is tried on this data. Observations, recorded and not acted on:
- The flag fires in more than half of games, so "non-primary QB over 17 games" is a weak signal.
- Both models trail the closing spread by about 0.5 pts of MAE.

**Bearing on the Dec 19 PHI disagreement:** a QB-regime indicator does not measurably improve margins. The PHI gap stays a flagged disagreement. It is not repaired.
