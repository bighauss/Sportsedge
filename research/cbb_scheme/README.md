# CBB scheme-matchup challenger: KILLED at the design screen (2026-12-12). PAPER / 0u

**Verdict: KILLED.** No forward window was opened: the style interactions don't improve held-out predictions over Torvik's pregame projection.

## What was tested
- **Data:** Torvik `2026_super_sked.csv`, D1 games only. Each game's box score (column 50) feeds **point-in-time** season-to-date team profiles, built from strictly earlier dates with at least 5 prior games per team: 4,763 games.
- **Baseline:** Torvik's pregame projection (column 54).
- **Profiles:** offence and defence 3-point attempt rate, offensive rebounding %, turnovers per possession, free-throw rate, and pace.
- **Features:**
  - Margin: antisymmetric offence×defence interactions (A off × B def − B off × A def).
  - Total: symmetric interactions plus the pace gap.
  - All standardised on the training set.
- **Split:** fit on games before 2026-02-01 (2,768); test from Feb 1 on (1,995).

## Results

| target | in-sample | held-out MSE baseline | held-out MSE with matchups |
|---|---|---|---|
| margin residual | 3PAr t −1.97, ORB +2.35, FTr +2.32, TOV −0.53 | 123.574 | 123.595 (worse) |
| total residual | 3PAr +1.89, ORB +2.11, FTr +2.45, TOV +0.60, pace gap −0.58 | 291.221 | 291.625 (worse) |

- The in-sample t ≈ 2 terms don't carry out of sample, which is the signature of overfitting.
- The total model's intercept (+0.98, t 2.95) is the known level offset in Torvik totals, not a matchup effect. It belongs with the score-dispersion audit's total-level finding.
- Reopening this needs a new registration on an untested season.

## Reproduce
`python scheme_screen.py 2026_super_sked.csv` (numpy; the CSV is from barttorvik.com and is not committed).
