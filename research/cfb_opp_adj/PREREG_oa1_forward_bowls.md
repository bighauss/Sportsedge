# OA-1 forward bowl comparison. Preregistration (PAPER / 0u)

This is the next step that `RESULT_oa1_20261219.md` names: a forward comparison of OA-1 against the frozen CFB model's full projection and against DK. It is written, and its projections are frozen, **before any listed game kicks off**.

## Frozen inputs
- **Projections:** `FROZEN_oa1_forward_bowls_20261226.json`, sha256 `1f7d7170418463ed58142d43cebb20130d8ee04544a291d1537b533f5a8ade80`. It was made by `forward_bowls.py` at freeze 2026-12-26T17:00:00Z.
- **Model:** OA-1 with exactly the screen constants (half-life 120 d, ridge 8). It is fitted on 2,775 completed games from 2024–2026 that started before the freeze (latest 2026-12-25). The CFBD files are saved locally from the Dec 19 capture and the 2026-12-26 00:38Z postseason file; their sha256 values are inside the frozen JSON.
- **Coverage:** 23 not-yet-played FBS-vs-FBS postseason games. One game (Virginia @ Northwestern, 17:00Z) is skipped because it kicked off at the freeze; it is also an owner exclusion.

## Comparison
For each listed game, the outcome margin m is home − away, final score, overtime included.
1. **Primary:** paired `|m − frozen| − |m − OA-1|` on the games that have a **pre-kickoff frozen-model card** from a SportsEdge bowl run (`cfb_run_it.py` projected margin, same home/away orientation).
   - Resampling: bootstrap over games, 2,000 resamples, seed 20261226.
   - **PASS** needs a mean > 0, CI lower bound > 0, and n ≥ 15.
   - n < 15 is **INCONCLUSIVE**, with no extension. A negative or zero-straddling CI is **REJECTED**, with no further variant under this hypothesis.
2. **Reported, never used to pass:** MAE of OA-1, the frozen model and the DK spread captured at each run, on the same games, plus the OA-1 total MAE.

## Rules
- Results come from a permitted free source after each game. CFBD is used only after 2027-01-01, per the quota hold; a second source cross-checks.
- Nothing in the frozen JSON is edited after the freeze, and the constants do not move.
- This changes **no card, weight or frozen file**. CFB stays at 0.30, and OA-1 is not used by `cfb_run_it.py`.
- Owner exclusions are flagged (`owner_excluded`). They stay in this research comparison, because it is research and not a card.
