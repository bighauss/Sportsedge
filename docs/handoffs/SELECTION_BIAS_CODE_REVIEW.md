# Selection Bias Code Review — #625 / #626

PAPER / 0u.

## #625 NFL (head 1630754d)
Admission uses prior opportunity EWMA only. Update after scoring includes low/zero usage. Schema v2. Prior results superseded. Tests enforce invariance. Pending exact-head CI + fresh historical rerun.

## #626 CFB (head 13b28516)
Identical pattern confirmed in `fit_cfb_prop_variance.py` and tests:
- Prior-only opportunity EWMA for admission
- Role collapse retained and updates next forecast
- Current opportunities cannot change admission
- Prior low usage blocks high-usage current game
- Schema v2-prior-role; prior results superseded

Both repairs appear to correctly eliminate the realized-game eligibility leakage identified by Perplexity. No production changes. Pending tests and fresh historical evaluation for both.