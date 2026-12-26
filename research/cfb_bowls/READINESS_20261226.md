# CFB bowl forward validation: readiness, 2026-12-26 (PAPER / 0u)

**Verdict: NOT READY. The first preregistered evaluation can't run in the 2026-27 bowl season.**
- At most 27 FBS games are still admissible, below the design's `n >= 35` per family.
- No forward log exists yet: 0 forecasts are logged.
- Under the design's own rules, the earliest a *powered* evaluation could run is during the 2027-28 bowl season, around 2027-12-20 (details in section 3).
- A descriptive, underpowered (`UNDERPOWERED_HOLD`) report on 2026-27 rows could run no earlier than 2027-01-26 UTC. That is after the national championship (kickoff 2027-01-26T00:30Z) and after second-source confirmation of its final.

The design is `docs/research/CFB_BOWL_FORWARD_VALIDATION_DESIGN_20261223.md`. Its registration time is the file's commit time: d5ac5e57, 2026-12-24T01:42:24Z.

Passing tests or logging rows is not validation. Zero families are validated, and nothing here claims an edge.

## 1. Where the season stands
Source: `results/SETTLEMENT_MATRIX_20261226.md` and `results/settlement_matrix_20261226.json`. They were built offline by `bowl_settlement_matrix.py` from:
- one CFBD `/games?year=2026&seasonType=postseason` response, captured 2026-12-26T00:38:00Z, sha256 `0c3e436e…185e`. It was kept privately; only statuses are committed, no scores.
- the existing 2026-12-19 scoreboard snapshot, used only for the CFP semifinals and title game that CFBD does not list yet.

| status | games |
|---|---|
| PRE_REGISTRATION_INADMISSIBLE (FBS, kickoff ≤ registration) | 17 |
| NOT_LOGGED_CLOSED (admissible, already kicked off, no forecast; never backfilled) | 3 |
| NOT_LOGGED_OPEN (admissible, not yet kicked off, no forecast yet) | 27 |
| OUT_OF_SCOPE_NON_FBS (Celebration Bowl, FCS/D-II/D-III championships) | 8 |
| logged / settled | 0 / 0 |

The three closed games are the Frisco Bowl, the New Mexico Bowl and the Hawaiʻi Bowl. CFBD shows them final; that is a single source.

The Frisco Bowl kicked off 18 minutes after registration. No pregame forecast of it was logged, so it stays NOT_LOGGED.

## 2. What the first evaluation needs (in order)
1. **Real pregame forecasts in the log**, one per game, family and side, each written before kickoff. `logged_utc < kickoff_utc` is now enforced by the logger. Each forecast needs:
   - a frozen-model projection for the bowl: neutral `hfa = 0`, `week = last regular week + 1`, opt-outs from a reviewed `--injuries` file (RUNBOOK §3);
   - a reciprocal two-sided DraftKings pair from the owner's own screenshots, for the no-vig `p_market`. There is no automated DraftKings capture; prices stay private and are referenced only by the sha256 receipt;
   - `p_model` for the logged side, with the receipt hash and the capture time.

   Today's first open game is the Pinstripe Bowl, 2026-12-26T17:00Z.
2. **A permitted second source for finals.** `models/common/second_source.py` uses the public ESPN scoreboard. The owner's 2026-12-25 correction allows ESPN as one of several sources. Settlement then runs through `record_settlement`.
3. **Evaluator items the design preregisters that the logger does not compute yet.** These are needed before any kill or promote decision:
   - the 10,000-resample block bootstrap clustered by kickoff date. The logger's p-value is a paired normal z-test;
   - reliability slope and intercept;
   - MAE and signed bias for margin and total. The log schema has no projected margin or total, so the projection must be logged too, or the `|bias| > 3.0` kill gate can't be checked;
   - Benjamini-Hochberg for secondary slices;
   - the bootstrap lower bound on hypothetical flat-1u PAPER ROI.

   Holm over the 4 primary families and the `Delta_Brier > 0` / `ECE > 0.06` kill flags are implemented as of commit fa4b890a.
4. **Enough sample:** `n >= 35` decided (non-push, non-void) games per family.
   - If every family were logged for all 27 open games, each would have at most 27 this season.
   - ML is lower still, because the owner's price scope drops moneylines outside −179/+199 and anything over +250.
   - 1H needs 1H lines in the screenshots.

## 3. Earliest date
- **Powered first evaluation.** Suppose all 27 open games are logged in a family and settle without pushes or voids. That family still needs 8 more decided games from the 2027-28 bowl slate, which reaches roughly 8 FBS bowls by about **2027-12-20**.
  - Any missed, pushed, voided or ML-scope-excluded game pushes this later.
  - With nothing logged yet, 2027-28 is the realistic season.
- **Descriptive underpowered report** on whatever 2026-27 rows get logged: no earlier than **2027-01-26 UTC**.
  - It would carry `UNDERPOWERED_HOLD` on every family.
  - It can't count toward promotion.

## 4. Logger audit (2026-12-26): defects fixed in research code
Each defect was reproduced on the original file and is now covered by `test_bowl_forward_logger_hostile.py`:
- **Late write:** a backdated `captured_utc` could be logged after kickoff.
- **Registration date:** `registration_utc` was caller-chosen and could predate the design commit.
- **Duplicate IDs:** a whitespace variant of `game_id` bypassed the duplicate check.
- **No side:** forecasts recorded no side, so W/L was undefined.
- **No score-based settlement** for pushes, OT, 1H or cancelled games.
- **Future settlement:** a `settled_utc` in the future was accepted.
- **Holm family count:** the count shrank to whichever families had data.

**Residual risk.** Deleting the tail of the log can't be detected from the file alone. Publish the latest `entry_hash`, without any prices, somewhere outside the file after each slate.
