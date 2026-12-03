# K1 results — MLB starter strikeouts projection: **PASS vs naive baselines (projection only, no market test)**

PAPER / 0u / NON_COUNTED. Pre-registration: `PREREGISTRATION.md` (commit 06cbb58, pushed before any run).
Aggregate only: `k1_results.json`. Statcast pitch data (sportsdataverse-data releases, Savant upstream) are NOT committed.
Frozen `models/mlb/sportsedge_mlb_model.py` untouched.

Walk-forward by date: each day is projected from earlier dates only; state is updated after the day is scored.

| season | starts | MAE K1 | MAE B1 (no opp) | MAE B0 (season mean, Poisson) | K1-B0 MAE diff (95% day-block CI) | K1-B1 |
|---|---|---|---|---|---|---|
| 2024 (reported) | 4,858 | 1.832 | 1.870 | 1.929 | -0.098 [-0.128, -0.071] | -0.039 [-0.051, -0.027] |
| 2025 TEST | 4,860 | 1.815 | 1.842 | 1.911 | -0.097 [-0.123, -0.071] | -0.027 [-0.037, -0.017] |
| 2026 TEST | 4,858 | 1.823 | 1.839 | 1.881 | -0.058 [-0.083, -0.033] | -0.016 [-0.025, -0.007] |
| pooled TEST | 9,718 | 1.819 | 1.840 | 1.896 | -0.077 [-0.094, -0.059] | -0.021 [-0.029, -0.014] |

Pooled TEST log loss, P(K > line), K1 vs B0: 3.5: 0.592 vs 0.630; 4.5: 0.638 vs 0.677; 5.5: 0.593 vs 0.633;
6.5: 0.485 vs 0.517; 7.5: 0.359 vs 0.385 (Brier also better at every line). Calibration slope 0.97, intercept 0.002.
Criteria: C1 MAE CI below 0 both seasons PASS; C2 log loss all lines PASS; C3 slope in [0.9, 1.1] PASS. Opponent term: KEEP.

Caveats (honest):
- Uses the ACTUAL starter (first pitcher). Pregame you only have the probable starter; scratches/openers add error.
- 2026 is slightly over-forecast at the top bins (predicted 0.59-0.83 vs observed 0.57-0.80): watch for drift.
- This beats naive baselines only. Books already price K props with similar inputs. **No evidence of an edge vs
  DraftKings**: no free, licensed, timestamped K-prop line history exists in the source registry.
- Capture needed for a market test: daily DK pitcher-strikeout lines + prices with capture timestamps before first
  pitch (ODDS_API_KEY Actions secret; The Odds API `pitcher_strikeouts` market on event odds), joined to MLBAM ids,
  stored as private receipts; then a pre-registered test of K1 vs DK no-vig (log loss, ROI with day-block CI, CLV).

## Market test (added Dec 2 2026, MK1)
Against DraftKings closing strikeout props, Sep 15-27 2026 (307 starts), K1 loses: log loss 0.740 vs DK no-vig 0.686,
diff CI [+0.032, +0.079]; 230 flat bets at edge >= 3pp, ROI -9.1% [-20.0%, +1.0%]. See `../mlb_market_test/RESULTS.md`.
Beating naive baselines is not edge. K1 stays research-only.
