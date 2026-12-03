# CBB challenger v2.3: research checkpoint (RESEARCH-ONLY, NOT PROMOTED)

Tag: `cbb-challenger-v23-checkpoint-20261202`. Status: PAPER / 0u / NON_COUNTED. This is **not** a production candidate and is not eligible for promotion.
Config sha256: `b2080bc56063a50872a2d994bd81956d918eb88cef2b5d15c970c998019499c2`. The config and source file hashes are in `CHECKPOINT_CONFIG.json`.
The v2.2 frozen base predictions use Cfg22 sha256 `2470fd1462a07c3eecef0084e0f71eb9b78d270d10da09cecca96911a9216ac6`.

**Result (dev seasons only):** no market-residual variant beats the DraftKings/ESPN BET close.
DK margin MAE on 2025-26 from Dec 15 (n=3,896): market 8.758, best variant 8.763.
The full table is in `results/v23_dev.json`.
The spent 2026-11-10..12-01 holdout was not used and must not be used for tuning.

Any further test of this checkpoint must be prospective: captures taken after this tag, with the capture timestamp earlier than tip.
Also included (research only):
* D15 fix: prospective training refresh and the CT day boundary.
* D17 fix: grading now also queries the previous ESPN (US-date) scoreboard for evening tips.
* `research/cbb_ml_edge_diagnosis/`: the 20%+ moneyline edge diagnosis.
