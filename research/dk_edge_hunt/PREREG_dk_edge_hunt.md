# PREREGISTRATION: DraftKings NFL prop edge hunt on PropLine's record (five fixed tests)

Owner objective, #57, 2026-12-06: "identify legitimate, statistically validated betting opportunities where SportsEdge has
an advantage over DraftKings". PAPER / 0u.

This file and `dk_edge_hunt.py` were pushed **before** any milestone-ladder outcome or cross-book comparison
below was computed.

## Data and its limits
- PropLine `nfl_graded_props_14d.csv.gz`, CC BY 4.0, SHA-256 `053f6a5e…`. It is held in the owner's Drive and not
  committed. It covers NFL 2026 weeks 2-3, 32 events.
- `bookmaker = draftkings` rows are **PropLine's record of DraftKings (an aggregator)**. They are not an original DK
  source chain and not our rendered-page receipts.
- **Not fresh.** Main-line Over/Under outcomes were already read in aggregate for the P1R holdout (over rates and Brier).
  The **milestone ladder** rows ("N+ Receiving Yards") and every cross-book comparison have not been computed on outcomes.
- **Consequence.** Nothing here can be VALIDATED: the data is an aggregator record, in-sample, from 2 weeks. The best possible
  verdict is `PROMISING_CANDIDATE`, which needs a forward test on our own DK captures.

## Prices and settlement
- Only `closing_price` and `opening_price` are used, and only with `closing_at`/`opening_at` before `commence_time`.
  `price_american` is not used: it can be a post-kickoff price.
- **Settlement** is PropLine `resolution`. Void rows are counted, not scored. For main lines this agreed with nflverse
  on 801/801 rows. For milestones it is cross-checked internally (won iff `actual_value` ≥ N), and disagreements are
  counted and excluded.
- **Consensus books** (fixed): pinnacle, fanduel, betmgm, betrivers, fanatics, hardrock, bovada, betway, betonlineag,
  lowvig. The following are excluded:
  - exchanges and prediction markets (kalshi, polymarket_us, novig, prophetx);
  - DFS/pick'em (prizepicks, underdog, sleeper, dabble, parlayplay);
  - fliff, rebet and courtside.

  Kalshi is NOT_PERMITTED: its rows are never read.

## Tests (k = 5, one-sided, α = 0.01 each)
Each test measures ROI = mean profit per 1u at DK's price.

| id | bet | rule |
|---|---|---|
| H1 | DK milestone ladder, favourite side | every milestone row with DK close raw implied ≥ 0.70 |
| H2 | DK milestone ladder, longshot side | every milestone row with DK close raw implied ≤ 0.30 |
| H3 | DK main Over/Under at close, the side DK prices **cheaper than consensus** | DK raw implied on a side ≤ consensus no-vig P(side) − 0.03 |
| H4 | as H3, at **opening** prices | DK `opening_point` = consensus `opening_point` |
| H5 | DK milestone when cheaper than DK's own main line | milestone N = main closing point + 0.5, and milestone raw implied ≤ main-over no-vig (power) − 0.02 |

Details:
- **Consensus.** The consensus no-vig probability is the median, across books, of each book's two-sided no-vig probability,
  using the **multiplicative** method at the same point. It needs at least 2 consensus books.
- **H3/H4 sensitivity.** Each is re-run with the consensus taken by the additive, power and Shin methods. These reruns are
  sensitivity checks only. A pass must survive all four.
- **Inference.** An event-clustered bootstrap: 5,000 reps, seed 20261206. Within a game, bets are correlated, so every
  rep resamples whole events. p = (1 + #reps with ROI ≤ 0) / 5001. A test passes if p < 0.01, ROI > 0, and there are at least 100
  bets from at least 15 events.
- **Descriptive only.** Milestone calibration by implied-probability bucket (favourite-longshot curve), main-line over
  rate by market, and DK open-vs-close Brier.

## What results mean
- **Pass:** `PROMISING_CANDIDATE_NEEDS_FORWARD_DK_CAPTURE`. It is still 0u.
- **Fail:** the definition is retired. It is not re-cut with other thresholds.
- Negative ROI on a side is evidence that DK prices that side well, or overprices it for the bettor, under these rules.
  It is not an edge.

## Amendment A1 (2026-12-06, after the first run; settlement only)
**Defect.** On Over/Under rows, PropLine's `resolution` is graded against its `line` field. That field is a later line
and differs from `closing_point` in 841 of 942 DK pairs; graded against the bet's own point, the resolution disagrees
on 367 rows.

**Fix.** Main lines (H3, H4 and the open/close descriptive) now settle as `actual_value` vs the bet's own point. Over
wins if the value is greater, under wins if it is less, and an equal value is a push. The P1R holdout found PropLine's
`actual_value` agrees with nflverse on 801/801 rows. Milestone settlement is unchanged: 23,378/23,378 rows are
internally consistent (`actual_value` ≥ N).

**What was seen first.** Bet selection for H3, H4 and H5 uses prices only and does not change. Before this amendment
I saw the following, and nothing else of their outcomes:
- the bet counts: H3 0, H4 5, H5 0;
- H4's 5-bet ROI;
- the wrong 0.35 over rate.

**Also added.** An outcome-free descriptive of price gaps: DK vs consensus, and milestone vs main.
