# CBB-S1 structural fix: hold-out result. PAPER / 0u

`PREREG.md` and `FORWARD_PREREG.md` were committed at 2026-12-26T01:13:21Z (`cab1b628`). The
hold-out was scored once, at 2026-12-26T01:13:26Z (`cbb_s1_holdout.json`). No edge is claimed.
CBB card model weight stays 0. Only aggregates are published.

## Hold-out (2026-12-06 to 12-19, 441 DK games, 14 date clusters)

| Test | MAE baseline → S1 (DK) | Δ baseline − S1 [date-cluster 95% CI] | game-cluster CI | Holm p | Verdict |
|---|---|---|---|---:|---|
| S1 total | 14.758 → 14.302 (13.625) | +0.456 [−0.010, +0.907] | [−0.024, +0.947] | 0.114 | **FAIL** |
| S1 margin | 10.849 → 10.921 (9.028) | −0.072 [−0.787, +0.861] | [−0.642, +0.492] | 0.875 | **FAIL** |

Secondary reads (no promotion):
- S1 is worse than DK: total MAE −0.68 [−1.07, −0.26], margin −1.89 [−2.56, −1.13], ML log loss
  0.5315 vs DK no-vig 0.4604 (−0.071 [−0.091, −0.052]). Baseline ML log loss 0.5468.
- Totals: slope of actual on projection 0.848 [0.686, 0.950] (baseline 0.597 on the fit split), so the
  over-dispersion is largely repaired. But the level moved: total bias +3.89 (baseline −0.56) and
  possessions bias +1.95 (baseline −0.98). League pace rose in December, after falling through
  November, and the 14-day level lags it.
- Margins: home-margin bias +3.10 (baseline −3.41, DK +0.50). HCA fixed at the prior (3.39 points
  applied) under-predicts home margins in this replica. The shrunk ratings understate home-heavy
  hosts, so the true HCA is not the only thing the HCA term has to cover. S1h (HCA estimated, λ_h =
  1000, 6.77 points applied) has home bias +0.41 but margin MAE 11.055, again no better than baseline
  (−0.21 [−0.71, +0.41]). Margin slope 1.21 [1.08, 1.37]: ratings at λ_e = 3 are now slightly too
  compressed on the hold-out.
- Signal slope vs DK: total 0.093 [−0.152, 0.362], margin −0.094 [−0.230, 0.066]. No information beyond DK.

**Verdict: FAIL on both primary tests.** The structural fix corrects the shape of the totals
(slope 0.60 → 0.85) and is directionally better on total MAE, but not significantly, and it trades
the old biases for new ones of the opposite sign (pace level lag; home edge under-applied). Nothing
is promoted. The forward test (`FORWARD_PREREG.md`) was registered before this scoring and runs
unchanged on free Torvik box scores from 2027-01-02; its parameters are not refit after this result.

## Reproduce
```
python research/cbb_struct_fix/cbb_s1.py prior --torvik super_2022.csv super_2023.csv super_2024.csv super_2025.csv --out cbb_s1_hca_prior.json
python research/cbb_struct_fix/cbb_s1.py grid  --boxes cbbd_games_teams.raw.json --lines cbb_lines_s2027.json --rows ROWS_LOCAL.json --prior cbb_s1_hca_prior.json --out grid.json
python research/cbb_struct_fix/cbb_s1.py fit   --grid grid.json --out cbb_s1_params.json
python research/cbb_struct_fix/cbb_s1.py score --boxes cbbd_games_teams.raw.json --lines cbb_lines_s2027.json --rows ROWS_LOCAL.json \
    --params research/cbb_struct_fix/cbb_s1_params.json --prereg research/cbb_struct_fix/PREREG.md --out cbb_s1_holdout.json
```
