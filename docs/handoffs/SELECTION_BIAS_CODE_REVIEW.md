# Selection Bias Code Review — #625 / #626

PAPER / 0u.

## #625 NFL (head 1630754d)
Inspected `research/prop_variance/fit_nfl_prop_variance.py` and tests.

Key change: admission uses prior opportunity EWMA only. Update after scoring includes all observed player-games (low/zero usage retained). Schema v2. Prior results superseded.

Tests cover:
- Role collapse scored and updates next forecast
- Current opportunities cannot change admission
- Prior low usage blocks high-usage current game

Appears to eliminate the in-game eligibility leakage. Pending exact-head CI and fresh historical rerun.

## #626 CFB
Same pattern applied. Pending identical verification.

No production changes.