# adjEPA filter test (2021-2025, no look-ahead) - FAILED, context only

Data: data/pbp_team_week_hist @ 010f537 (sha 85d5c6ca...). In-season ridge (lambda 3, 6-wk half-life), prior weeks only, weeks 5+. R2 walk-forward on same games. Breakeven 52.4%.

| R2 vs spread | R2 alone | R2 + adjEPA agrees |
|---|---|---|
| >=1 | 381-401 48.7% | 132-144 47.8% |
| >=2 | 278-278 50.0% | 92-96 48.9% |
| >=3 | 184-194 48.7% | 61-62 49.6% |

adjEPA alone: >=.03 358-358 50.0%; >=.05 285-268 51.5%; >=.08 183-167 52.3%.

NGS rec-yds correction (2026, fit wk5-8, test wk9-12, n=323): P1 MAE 24.31 -> 25.02 (worse).
