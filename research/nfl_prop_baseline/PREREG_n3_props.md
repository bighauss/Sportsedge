# PREREG: N3, the NFL prop families frozen N2 does not price (shadow, forward only)

Status: **PAPER / 0u / SHADOW, NOT ADOPTED.** This is research only. Nothing here is a validated play.

Owner go (relayed Dec 12, 2026): for the NFL and MLB, price the full DraftKings board, one-sided and two-sided. That go covers building and testing, **not adoption**. Adoption needs this test to pass and Isaac's sign-off.

Freeze: the commit that adds this file. It must land before the first capture it scores, the week-14 early window (Dec 13, 2026).

## Model (frozen)

**Code:** `n3_props.py`, constant `N3_EDGES`.

**Families**

| DK label | Stat | Who |
|---|---|---|
| Passing TDs | passing_tds | QB |
| Pass Attempts | attempts | QB |
| Completions | completions | QB |
| Rush + Rec Yards | rushing_yards + receiving_yards | RB / WR / TE / FB |
| Anytime TD | rushing_tds + receiving_tds | QB / RB / WR / TE / FB |

Anytime TD is treated as Yes = Y ≥ 1, so its line is 0.5.

**Projection:** the P1R projection, i.e. the frozen `props_model.History` with HL 8, K 1, at least 3 prior games, and a QB history restricted to offense_pct ≥ 0.5. There is no injury (N1) or depth (m2) multiplier.

**Pricer:** the frozen empirical-ratio pricer, with TRAIN seasons 2018–22 and MIN_BIN 200. Edges come from TRAIN forecast quantiles by a fixed rule, rounded to 3 dp:
- QB stats: quintiles;
- non-QB stats: deciles.

Pricer table sha256 = `f0ddce7ac6cb681bd8a01723ab8d4ca8d7867847f9fd26a0b0386e2bdad1109f`.

**Gate:** the frozen N2 gate (`n2_enroll.gate_rows`), with its market list replaced by the N3 list. Every row also needs:
- a capture sha that matches the receipt;
- a receipt source of `dk_rendered_page`;
- a prediction made before kickoff.

**Market probability:** a DK two-sided price, de-vigged with the power method (frozen `sportsedge_v5.devig_power`).

**One-sided Anytime TD** (Yes posted, No absent): recorded with `one_sided=True` and the vig-inclusive implied probability. These rows are **excluded from the primary test**.

## Development evidence (not counted)

`results/n3_fit_train2018_22_holdout2023_24.json` holds the 2023–24 holdout, which is calibration only (no DK prices). The line is 0.5 for TD and floor(f)+0.5 for the others.

| Family | n | mean p | hit | Brier (ref) |
|---|---:|---:|---:|---|
| anytime_td | 11,718 | 0.187 | 0.188 | 0.1389 (base rate 0.1526) |
| rush_rec_yards | 10,440 | 0.381 | 0.377 | 0.2317 (0.25) |
| passing_tds | 1,278 | 0.436 | 0.401 | 0.2369 (0.25) |
| attempts | 1,278 | 0.457 | 0.436 | 0.2466 (0.25) |
| completions | 1,278 | 0.450 | 0.445 | 0.2456 (0.25) |

A mechanics smoke on a Dec 6 capture used an injected clock and is **not evidence**: 216 rows priced, 46 refused with reasons.

## Primary test (k = 1)

**Population:** all two-sided rows with status PRICED_SHADOW, pushed with a SHA receipt before kickoff, from week 14 on. Graded from nflverse weekly stats; pushes and voids are excluded.

**Metric:** mean log loss of N3 minus mean log loss of the DK no-vig probability.

**Inference:** game-clustered bootstrap, 2,000 reps, seed 20261214, two-sided α = 0.05. N3 passes only if the upper 97.5% bound is below 0.

There is no incumbent model for these families (they were NO_MODEL), so the market is the only comparator.

**Stopping:** stop at 300 graded two-sided rows from at least 40 games, or at the end of week 18, whichever comes first.

**Futility:** at 150 rows, if the N3 point estimate is worse than DK by more than 0.02 log loss, stop and record FAILED.

## Secondary (descriptive, no adoption weight)

- Results per family.
- Calibration by decile of N3 probability.
- One-sided Anytime TD: flat 1u paper return at the DK price on rows where p_n3 × decimal − 1 > 0, with a game-clustered 95% interval. Smoke rows show N3 above the vig-inclusive DK price on long shots (mean 0.139 vs 0.117). That is a known risk of pooled bins, not an edge.

## Not allowed

- Refitting the edges or the table after this freeze.
- Adding families mid-test.
- Using closing lines or post-capture information.
- Backfilling windows that were not pushed before kickoff.

A FAILED result retires N3 as frozen.
