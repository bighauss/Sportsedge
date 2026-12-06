# PREREG C1: market-relative calibration challenger for card probabilities

Status: RESEARCH CHALLENGER, PAPER / 0u. Owner per-item go (#57, 2026-12-05). This is not a live change. The frozen
engine and its cards are untouched; C1 is computed beside them. Adoption would need this test passed plus
owner-specific approval.

## Question
Card rows carry the frozen model's `model_p` and the card's own no-vig `market_p` (pairs sum to 1). Does any
weight on the model improve on the market? C1(p) = market_p + w * (model_p - market_p).

## Fit (training only, done before any forward slate exists)
- Data: graded CBB card pool `graded_pool.csv` (SHA-256 3214397f…), rows with market_p and a WIN/LOSS outcome,
  slate dates 2026-11-30 … 2026-12-03 (524 rows, 84 games). The exposed Dec 4–5 cards are NOT used.
- One global w on a 0.00–1.00 grid (step 0.01), minimising log loss. Frozen result: **w = 0.00**
  (`c1_params.json`). So C1 currently equals the market.
- Chronological development check (historical, exposed, not evidence). For each date, w was fitted on the earlier
  dates and scored on that day:

  | Day | w | Log loss C1 | Log loss market | Log loss model |
  |---|---|---|---|---|
  | Dec 1 | 1.00 | 0.7161 | 0.6812 | 0.7161 |
  | Dec 2 | 0.11 | 0.6737 | 0.6751 | 0.6870 |
  | Dec 3 | 0.16 | 0.6789 | 0.6737 | 0.7281 |

  w = 0 is a legitimate result, not a tuning failure, and it will not be re-tuned on forward data.

## Forward test (untouched slates only)
- Eligible: card slates dated after 2026-12-05. Each slate needs an independent card receipt time (Drive
  createdTime of the card file). Only rows whose ESPN tip time is strictly after that receipt are scored.
- Fixed universe: every priced PROJECTION row the grader can settle. Pushes and unmatched games are counted, not
  scored. Nothing is dropped by market type.
- Primary comparisons (k = 2, α = 0.025 each), on log loss, game-clustered bootstrap (2,000 reps, seed 20261206):
  1. C1 − market. With w = 0 this is identically 0, which is reported as such.
  2. C1 − frozen model.
- Also reported: frozen model − market (the question the card cares about), Brier for all three, coverage.
- Stopping rule: decide only at ≥ 600 scored rows **and** ≥ 60 games, or on 2027-01-31, whichever comes first.
  Interim reports are labelled EXPLORATORY and are not decisions.

## Fixed-universe diagnostics (owner item 3: first-half and long shots)
These are reported on the same scored rows and are never live suppression:
- FIRST_HALF (`1H_*` bet types) vs FULL_GAME;
- LONGSHOT (price ≥ +400) vs NOT_LONGSHOT;
- BY_SPORT (CBB, CFB).

Each gets n, games, coverage share, log loss and Brier for C1, market and model, and a game-clustered CI for
model − market. One slate cannot establish persistent failure; no market is removed on this evidence.

## What would count
- C1 ≠ market (w > 0) beating BOTH the market and the frozen model at the stopping rule is the only path to a
  candidate.
- With w = 0, the honest expected outcome is: the frozen card model shows no edge over the no-vig market. Card
  value then has to come from elsewhere: line shopping, CLV timing, or a different model.

## Amendment A1 (2026-12-06, before any forward slate was scored; owner exact-code review #57 c7447929433)
- **C1 is RETIRED_AS_EDGE_CHALLENGER.** With frozen w = 0, C1 equals the market on every row, so its superiority
  gate cannot be met at any sample size. It remains only as a MARKET_ONLY_CONTROL. It is not refitted on forward data.
- **What is still scored daily:** the frozen card model vs the card's no-vig DK market (log loss and Brier,
  game-clustered CIs), plus the fixed diagnostics FIRST_HALF / FULL_GAME / LONGSHOT ≥ +400 / NOT_LONGSHOT / BY_SPORT.
  These are monitoring only. No market is dropped on one slate.
- **Defect repaired (owner repro: one synthetic slate supplied twice gave SCORED=2):**
  - A rows file supplied twice counts once.
  - Identity = (sport, ESPN event id, bet_type market|side|player, pick text incl. line).
  - Identical repeats inside a card are dropped; conflicting ones are rejected.
- **Snapshot policy:** across card revisions, the earliest receipted card wins for each identity. Later revisions
  are counted, not scored.
- **Receipt** (`--slate ROWS.json:RECEIPT.json`) must bind the exact card bytes to Drive. Accepted bases:
  - `drive_original`: md5Checksum equals the card's md5, and modifiedTime equals createdTime;
  - `drive_revision`: a revision whose md5Checksum equals the card's md5; its modifiedTime is the receipt.
  - An overwritten file with no matching revision is not scored.
- **Other checks:**
  - The params hash is pinned (cdd9803a…).
  - Probabilities must be in (0, 1) and outcomes in {0, 1}.
  - Slates after 2027-01-31 are refused.
  - The grader's own census (pushes, unmatched games, non-projection rows) is reported beside the scored census.
- **Grader output check:** `grade_cards.py` aggregates are byte-identical to e204009d/72c30f33 on the Dec 5 CBB card.

### Amendment A1.1 (2026-12-06, before any forward slate was scored)
The Drive connector exposes no md5Checksum, in either file metadata or revisions (checked on two real capture files), so
A1's md5 receipt could never bind, and every card would have been unscored. Replacement binding, `basis =
drive_single_revision`:
- the card is downloaded by its Drive file id;
- drive fileSize equals the local byte count;
- the revisions list has exactly one entry;
- modifiedTime equals createdTime, all read at download time.

The receipt is then createdTime. Anything else (revised, overwritten, size mismatch, unreadable) is counted, not
scored. The `drive_revision` basis is dropped because, without hashes, a revision cannot be matched to the bytes.

### Amendment A2 (2026-12-06, before any forward slate was scored; owner review #57 c7448391705)
Drive metadata (A1.1) is useful but is not cryptographic proof of the exact bytes before tip.
- A scored row is **SHA_VERIFIED_BEFORE_TIP** only if its card's SHA-256 appears in a `sha_receipt.py verify` output
  (branch claude/capture-integrity-check) whose GitHub server push time is before that row's tip.
- The **primary** block uses SHA-verified rows only.
- All rows, including METADATA_ONLY_UNVERIFIED, are reported separately and are never called verified.
- Card hashes are recorded and pushed by a scheduled receipts task several times a day. Rows whose tip precedes the
  push stay unverified.

## Amendment A2.1 (2026-12-06): receipts are re-verified, never trusted (RECEIPT-TRUST-01)
Owner review #57 c7448530490 found that a hand-written verify JSON (`{status: VERIFIED, push_utc, sha256}`) made a
row SHA_VERIFIED_BEFORE_TIP. The A2 test `test_sha_verified_split` did exactly that. From A2.1:
- `--sha-verify` takes sha_receipt.py POINTER files (repo, branch, full commit SHA, receipts path). Nothing else in
  them is trusted.
- The scorer loads the verifier from `--receipt-tool`, pinned by SHA-256 (`RECEIPT_TOOL_SHA256`). An unpinned or
  edited verifier aborts the run.
- A row is SHA_VERIFIED_BEFORE_TIP only if the verifier re-reads the committed receipts bytes from `--receipt-repo`'s
  git object store and the GitHub server's push activity for that repo/branch/commit shows a push **strictly** before
  the row's tip.
- Without a pointer or tool the row is METADATA_ONLY_UNVERIFIED. `receipt_unverified_reasons` gives the reasons.
- No scoring rule, threshold, stop rule or parameter changed. C1 stays RETIRED_AS_EDGE_CHALLENGER. PAPER / 0u.

## Amendment A3 (2026-12-06): EV-doubt diagnostic (owner go #57, build + test spec only; NOT adopted)
**Why.** The Dec 6 late card ranked rows claiming +25-32% EV against DK markets with ~4-7% margin. Exploratory,
IN-SAMPLE look at the graded pool already used for the C1 fit (524 rows, 84 games, Nov 30 - Dec 3; game-clustered
bootstrap, 4000 draws):

| Rows | n | Model said | Won | Won minus model (95% CI) | Model minus market log loss (95% CI) | ROI |
|---|---|---|---|---|---|---|
| claimed EV >= 10% | 248 | 62.5% | 47.2% | -15.3 pts (-24.6, -5.8) | +0.060 (-0.002, +0.121) | -9.2% |
| claimed EV < 10% | 276 | 56.4% | 51.4% | -5.0 pts (-14.7, +4.4) | +0.007 (-0.016, +0.031) | -5.4% |

This is hypothesis-generating only; the 10% threshold was proposed on #57 before this look.

**Fixed definitions** (`ev_doubt.py`): EV_DOUBT iff `model_p * decimal(price) - 1 >= 0.10`, recomputed (the card's
`ev` is not trusted), all markets. DIRECTIONAL_STACK (reported only): >= 2 rows in one game with the same Under/Over
direction.

**Forward test** (rows already deduped, receipt-bound and split by the A1-A2.1 rules; primary = SHA-verified rows;
slates after 2026-12-05). k = 2, alpha = 0.025 each, game-clustered bootstrap (seed 20261209, 2000 draws):
- H-A: on EV_DOUBT rows, model log loss minus market log loss > 0 (CI lower bound > 0).
- H-B: on EV_DOUBT rows, mean(won - model_p) < 0 (CI upper bound < 0).
Stop: 300 SHA-verified EV_DOUBT rows over 40 games, or 2027-01-31, whichever first. Report until then as EXPLORATORY.

**What passing would mean.** Only that the card model's high-EV rows are overconfident. Adoption, i.e. moving EV_DOUBT
rows out of the ranked card into MODEL_DOUBTED, needs Isaac's explicit sign-off after the result. sportsedge_v5.py
and every frozen artifact stay untouched. Failing leaves the card as is. Neither outcome is evidence of an edge.
PAPER / 0u.

## Amendment A3.1 (2026-12-06): repairs from the independent audit (#57 c7449148301). Still NOT adopted.
Written before any forward A3 outcome exists. No threshold, endpoint, alpha or stop size changed.

| Finding | Repair |
|---|---|
| P0 A3-PRICE: price 0 crashed (ZeroDivisionError); +inf, NaN, True passed `valid()` | Canonical American prices only: integer, not bool, finite, 100 <= abs(price) <= 100000. The scorer quarantines invalid rows as INVALID_PRICE. The annotator marks them INVALID_PRICE_OR_PROBABILITY. y must be a non-bool 0/1. |
| P0 RECEIPT-ROW-BINDING: rows JSON trusted as supplied | `--slate ROWS:RECEIPT:CARD.csv`. The original card bytes must hash to the receipt's card_sha256. Each row's (sport, game, bet_type, pick) must exist in those bytes, with identical price, model_p and market_p. Otherwise the row gets CARD_BYTES_NOT_SUPPLIED, CARD_BYTES_SHA_MISMATCH, ROW_NOT_IN_HASHED_CARD or ROW_FIELDS_DIFFER_FROM_HASHED_CARD and is not scored. |
| P1 inference: H-A used the legacy seed; H-B gave a CI from one game | Both endpoints use `boot_a3` (seed 20261209, 2000 draws, two-sided 97.5%). Both share the same guard: no interval under 5 games, EXPLORATORY under 30. A withheld interval can never pass. |
| P1 stop: no deadline, no frozen cohort | Decision rows are SHA-verified EV_DOUBT rows ordered by tip. The first chronological crossing of 300 rows AND 40 games freezes the cohort (rows tipping at or before the crossing). Decision is BOTH_ENDPOINTS_PASS only if H-A lower bound > 0 and H-B upper bound < 0. If `--as-of` reaches 2027-02-01T06:00Z (end of Jan 31 Central) without a crossing, the result is INCONCLUSIVE_DEADLINE_SHORTFALL, never a pass. |
| P1 retroactive enrollment | Only cards whose receipt is at or after A3 registration (GitHub push of 22082719, 2026-12-06T01:20:45Z) enroll. Earlier rows are described, counted in `not_enrolled_receipt_before_registration`, and never enrolled. |
| P2 stacks | SAME_SIDE_STACK (spread/ML backing one team, including 1H and alt) and DUPLICATE_IDENTITY were added. All stack flags are labelled heuristics, not correlation proof, and are outside the primary test. |

**Still open, not claimed fixed:**
- Outcomes (`y`) and ESPN `event_id` come from `grade_cards.py`. They are reproducible by re-grading from ESPN, but they are not yet authenticated row by row.
- The card has no ESPN ID, so a tampered event_id is not detectable from the card bytes.
- The card scorer does not consume `comment_receipt.py` (that is the capture checker's), so there is no pin to verify here.

Ranking, probabilities, units and frozen models are unchanged. PAPER / 0u.
