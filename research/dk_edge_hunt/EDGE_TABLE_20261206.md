# SportsEdge vs DraftKings: ranked edge table, 2026-12-06 (PAPER / 0u)

**Validated edges: 0.** No market family meets the owner's bar. That bar requires all of:
- genuine timestamped DK prices;
- independent history and an out-of-sample pass;
- +EV after conservative adjustment and across de-vig methods;
- no data defects, CLV where available, and multiple-testing control.

Nothing below is a play. "Market p" means DK's price-implied probability. "Model p" is SportsEdge's probability where a
model exists.

Sources are labelled by origin:
- **DK-CAPTURE**: our own rendered-page DK captures with receipts.
- **PROPLINE-DK**: PropLine's CC-BY record of DraftKings. This is an aggregator, not an original DK source chain.
- **NFLVERSE**: nflverse closing lines. The book is unnamed, so these are not DK.

## 1. Validated edges

| rank | market | n | result | verdict |
|---|---|---|---|---|
| — | none | — | — | **0 validated**. Reported as zero rather than forcing selections. |

## 2. Promising candidates (need more evidence; none is bettable)

| rank | market | sample | historical performance | uncertainty | model p | market p | evidence / what's missing |
|---|---|---|---|---|---|---|---|
| 1 | MLB pitcher strikeouts: K1 lean vs DK **opening** price | 134 acted / 111 events (PROPLINE-DK) | DK's close moved toward K1's side by a mean +1.7pp; 66% of rows moved toward it | 97.5% CI [+0.75, +2.59]pp; prereg pass. Beyond-reversion coefficient 0.096, CI [0.045, 0.149] | K1 per row | DK open, no-vig | A naive lean back toward 50% shows **more** CLV, +3.0pp, so most of the CLV is reversion. K1 **loses** to DK's close on Brier (0.268 vs 0.247). Profit at the opening price is **untested**. Off-season, so the forward DK capture waits for 2027. |
| 2 | MLB batter hits: H1 lean vs DK open | 3,315 open/close rows / 174 events (PROPLINE-DK) | Moves beyond reversion toward H1: coefficient 0.089 | CI [0.067, 0.113]; prereg A2 pass | H1 mean 0.569 | DK 0.573 | **Fails vs DK close**: Brier A1 CI [−0.0005, +0.0041]. Same missing open-price ROI test. Off-season. |
| 3 | NFL receiving-yards Overs at DK close | 127 rows / 11 games (DK-CAPTURE) + 320 / 32 games (PROPLINE-DK) | Over rate 0.575 in our captures, but **0.509** in the independent PropLine set; pooled 0.528 (n=447) | Pooled 95% CI [0.482, 0.574], before game clustering (wider with it) | P1R-B mean 0.42-0.44 | DK ≈ 0.47-0.50 | **Did not replicate** independently. It stays only as an N2 forward-test cell (Weeks 13-18). |
| 4 | CBB team totals following game-total moves ("derivative lag") | Dec 4-5 morning vs close: game total moved in 21 games | TT sum moved with the total in 17, **unchanged in 4**, opposite in 0 | Too few cases; no outcome test | — | DK early and close | NO_OUTCOME_TEST. It would need timestamped early-vs-late captures with the lag window recorded, and a preregistered bet-the-stale-TT test. |

## 3. Rejected (tested; no edge)

| market | sample | performance | uncertainty | model p | market p | evidence |
|---|---|---|---|---|---|---|
| **SportsEdge CBB/CFB model picks vs DK** (all families) | 1,137 unique graded picks / 203 games, Nov 11-Dec 3 (DK-CAPTURE) | ROI **−2.1%**; hit 50.5% | Game-clustered 95% CI [−11.4%, +7.3%] | **0.593** claimed | 0.519 | The model claims about 8pp more than it delivers. Disagreement with DK ≠ DK wrong. |
| SportsEdge picks with claimed EV ≥ 10% | 616 / 160 games (DK-CAPTURE) | ROI +1.3%; hit **50.5%** | CI [−12.9%, +14.7%] | **0.619** | 0.504 | The biggest "edges" hit at the market rate. |
| NFL props: P1R / P1R-B / P1R-C vs DK close | 801 rows / 32 games (PROPLINE-DK, fresh holdout) | Log loss: P1R 0.827, P1R-B 0.770, P1R-C 0.762, **DK 0.693** | Prereg C2/C4 fail: CI entirely worse than DK | per row | DK no-vig | DK is better calibrated. P1R-B CLV: +0.1pp, CI [−0.3, +0.5]: **no CLV**. |
| MLB K1 / H1 probabilities vs DK close | 311 / 169 events; 3,099 / 173 events (PROPLINE-DK) | Brier K1 0.268 vs DK 0.247; H1 0.2411 vs 0.2393 | Prereg fails | — | — | DK's close is better. Candidates 1-2 concern **open** only. |
| DK milestone ladder favourites ("N+ yds", implied ≥ 70%) | 1,507 / 32 events (PROPLINE-DK; fresh) | ROI **−5.0%**; hit 0.800 vs implied 0.842 | Event-clustered CI [−9.6%, −0.9%] | — | 0.842 | Prereg H1 fail, retired. |
| DK milestone longshots (implied ≤ 30%) | 5,993 / 32 events (PROPLINE-DK; fresh) | ROI **−24.2%**; hit 0.091 vs implied 0.105 | CI [−43.5%, −1.5%] | — | 0.105 | Prereg H2 fail, retired. This is the worst place to bet DK. |
| DK main props priced cheaper than other books (stale DK) | 817 close / 790 open pairs with ≥ 2 books (PROPLINE-DK) | Only **1** close pair and 5 open pairs were ≥ 3pp cheaper than consensus | Median DK price is 2.4pp **dearer** than consensus no-vig | — | — | H3/H4: INSUFFICIENT_SAMPLE because DK basically never lags. |
| DK milestone rung vs DK's own main line | 930 matched rungs (PROPLINE-DK) | **0** rungs cheaper than the main Over | Gap 1.7-3pp, always dearer | — | — | H5: the ladder is internally consistent. No alt-line distortion. |
| DK team total vs DK game total + spread | 543 TT rows, CBB + CFB (DK-CAPTURE) | 447 consistent within 1.5 pts; 6 off (CFB); 90 = capture defect | — | — | — | No DK inconsistency. See Data defects. |
| DK alt-total ladders | 69 ladders (DK-CAPTURE) | 0 monotonicity violations; main vs ladder interpolation median gap 0.35pp | — | — | — | No distortion. |
| NFL classic trends ×8 (home dogs, bye dogs, division unders, short rest, post-blowout fade, double-digit dogs, all dogs, all unders) | 2018-24 discovery: 86-1,835 bets each | Best: all underdogs 52.1% ATS, p = 0.055; nothing near the 0.00625 bar | 2025-26 holdout descriptive: 38-52% | — | NFLVERSE (not DK) | 0/8 advanced. All retired. |
| NFL wind → totals | 187 outdoor games, 2025 (NFLVERSE) | Slope −0.35, p = 0.115 | Dome placebo clean | — | — | Retired by owner decision. |

## 4. Market families: systematic DK weakness?

| family | finding |
|---|---|
| Main player props (yds/rec) | **Near-efficient.** DK close Brier ≈ 0.25 (coin-flip level, as expected at a balanced line). It beats every SportsEdge model. De-vig method changes P(over) by ≤ 0.5pp. |
| Milestone / alt ladders | **A DK strength, not a weakness.** Bettor ROI is −5% on favourites (implied ≥ 70%) and −24% on longshots (≤ 30%). Every implied-probability bucket hits below its price. |
| Anytime TD | 421 one-sided rows. De-vig method gap 2.2-3.5pp, which exceeds most claimed edges, so any ATD "edge" under 3.5pp is inside de-vig uncertainty. NO_MODEL for TD vs usage. |
| Game lines (spread/total/TT) | Internally consistent. Our model's CBB/CFB picks show no edge. |
| Cross-book staleness | DK rarely lags consensus on NFL props: 1/817 at close. |
| Open-vs-close | MLB openers revert toward 50% (exploitable only if profitable at the open price, which is **untested**). NFL prop opens show no SportsEdge CLV. |

**Systematic DK weakness established: none.**

## 5. Not tested (inventory, not dropped)
- Props lagging injury or lineup news: **NO_DATA**. There are no paired timestamped news + DK price snapshots. The inactives capture is NO_DATA.
- TD price vs usage: **NO_MODEL**.
- Archetype/matchup mispricing: **NO_MODEL** validated.
- Overreaction to recent player performance: **NO_DATA** at prop level. The ATS version (T5) was retired.
- NFL derivative markets (1H/quarters) vs full game: **NO_DATA** in the NFL captures.

## 6. Data defects (must be fixed before any edge claim)

Correction (#57 7455829516): defect 1 was already known. `dk_capture.arbiter` quarantines it, and the edge dashboard takes roles from the TT ladder because of it. It was rediscovered tonight, not found.
1. **`cbb_lines_20261202_close.csv`** (sha256 `032268fe…`) records the Spread line and Moneyline price columns **from the away side**.
   - Every other capture records them from the home side; the spread sign flipped vs the same-day morning capture in 38/38 games.
   - Totals and team-total labels are correct.
   - Nothing on main reads its spreads or moneylines. The edge dashboard took roles from the TT ladder, so it is unaffected.
   - Any future CLV or grading on that file must flip the sides.
   - The capture should add an explicit side-team column.
2. **PropLine `resolution` on Over/Under rows** is graded against a later `line` field, not the bet's point. They differ in 841/942 DK pairs.
   - Settle main lines on `actual_value` vs the point. Amendment A1 does this.
   - Milestone settlement is consistent: 23,378/23,378.
3. An earlier result already disclosed: aggregates that were claimed as committed but gitignored (fixed f1dcadf5).

## Evidence and commits (branch `claude/capture-integrity-check`)
- Trends: prereg `39520974`, result `9a4a6c71` (`research/trends/`).
- DK edge hunt:
  - prereg `61e5cbdc`;
  - amendment A1 + results `07ee550b`;
  - TT consistency `10a9bbc1`, `c4d896c4` (`research/dk_edge_hunt/`).
- Graded pool ROI: computed tonight from local `graded_pool.csv`. This was a post-hoc descriptive, not a preregistered test.
- Earlier evidence:
  - `results/propline_holdout_20261205.json`;
  - `research/prop_clv/*` on `claude/mlb-k1-propline-20261205`;
  - `out_census/dk_census_20261206.json`;
  - `research/weather/results/result_nfl.json`.

**Multiple testing.** Tonight's preregistered tests were 8 (trends) + 5 (edge hunt). Every one failed or lacked sample at its own
Bonferroni level, so no correction can create a pass.

## What would produce a validated edge
1. **N2 forward test** on our NFL DK captures (Weeks 13-18), already frozen. It answers whether any model beats DK's close.
2. **An open-price ROI test** for MLB K1/H1 leans, preregistered before 2027 data, plus forward DK captures of openers.
3. **Timestamped injury/lineup news paired with DK snapshots**, needed for the "props lag news" hunt. It needs owner-approved capture timing.
