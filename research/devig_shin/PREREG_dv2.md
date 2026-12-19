# DV-2: no-vig method comparison across NFL, CFB and CBB. Preregistration (PAPER / 0u)
Committed **before** any DV-2 result was computed. Owner directive, Dec 19.

## Methods
All six are applied to two-way prices. Implementations reuse `research/audit/master/odds.py` for multiplicative, additive, power and Shin; odds-ratio is added in the screen.
- **P, proportional:** `p_i / Σp`. This is the current default in most runners.
- **A, additive:** `p_i − (Σp − 1)/2`.
- **S, Shin.**
- **W, power:** `p_i^k`, with `Σ = 1`. This is `POWER_V1` in frozen v5.
- **O, odds-ratio:** `q_i/(1−q_i) = (p_i/(1−p_i))/c`, with `Σ = 1`.
- **L, logarithmic.**

**Equivalences, checked in code and never counted twice:**
- (1) **S ≡ A for two outcomes.** The screen asserts a maximum |S − A| below 1e-9 on every row. If that holds, S is reported as A.
- (2) **L ≡ W.** The CRAN `implied` package documents that Buchdahl's "logarithmic" method is the power method, `p_i = r_i^(1/k)`. L is therefore reported as W, not as a separate method.
- That leaves three independent challengers against P: A, W and O.

## Data (free, pre-existing integrations only)
| sport | market | source | book | rows |
|---|---|---|---|---|
| NFL | ML, spread, total | nflverse `schedules` (warehouse capture of Dec 19) | not stated by nflverse (**not DK**) | 2006–2026 REG and POST |
| CFB | ML | CFBD `/lines`, provider DraftKings | DK | 2023–2026 |
| CBB | ML | CBBD `/lines`, provider "Draft Kings" (windowed, under the 3,000-row cap) | DK | 2025-26 and 2026-27 to date |

- **NO_PRICE in these sources:** CFB/CBB spread and total prices (lines only), and all team totals, period markets, alternates and player props.
- Those markets can be scored only on our own captured DK boards, which are private and small. That is a separate forward read and is not part of this screen.

## Chronological split
Nothing is fitted (each method solves within each market), so the split only guards against choosing the method after seeing the data. Each sport's **confirm** set is fixed now:
- **NFL:** 2024 to 2026 to date. Exploration: 2006–2023.
- **CFB:** 2026 season. Exploration: 2023–2025, which DV-1 already used.
- **CBB:** 2026-27 to date. Exploration: 2025-26.

## Primary family and multiple testing
- **Family:** 3 challengers (A, W, O) vs P × 5 cells (NFL ML, NFL spread, NFL total, CFB ML, CBB ML) = **15 tests**, scored on the confirm sets only.
- **Statistic:** mean paired log-loss gain (P minus challenger) on the side priced first (home, or over). Ties and pushes are excluded.
- **Inference:** bootstrap with 2,000 resamples, clustered by week (NFL/CFB) or game date (CBB), seed 20261219. Two-sided p = 2·min(share ≤ 0, share ≥ 0). Holm correction at α = 0.05.
- **A cell's challenger is SUPPORTED if:** it passes Holm, its gain > 0, *and* the exploration set has the same sign. Otherwise it is not supported.

## Secondary (reporting only, never a pass)
- Segments: favorite strength (0.5–0.6 … 0.9+), a longshot side at +300 or more, overround tertiles, season.
- **Edge impact:** the distribution of |q_method − q_P|, and the share of rows where it is ≥ 1 pp and ≥ 2 pp. This shows how much the choice moves a market-relative edge estimate.

## Fixed rules
- EV for any bet stays **model probability × offered DK price**. Devig only affects market-relative comparisons and calibration benchmarks.
- No production change. A switch needs a forward read on captured DK boards and the owner's go.
- **D13 is logged separately:** frozen v5 uses POWER_V1 while most runners use proportional. That is an inconsistency, whatever DV-2 shows.
