# SportsEdge projection coverage map (origin/main 145a0487, Dec 3 2026 CT)

PAPER / 0u / NON_COUNTED. No market below is proven better than DraftKings out of sample. Scope per owner (Dec 2): CBB, CFB, NFL (locked models audit-only; new challengers allowed), MLB, PGA (maintained). NBA/NHL out of scope.

| Sport | Family | Market | Status | Code | Tests | Evidence | Data gap | Next |
|---|---|---|---|---|---|---|---|---|
| CBB | game | spread | FROZEN_PROD + CHALLENGER(v2.2/v2.3, XB1 rejected) | models/cbb/sportsedge_cbb_model.py (pinned f02dd29e), cbbd_paper_card.py, cbb_pricing.py, cbb_run_it.py | models/cbb/test_*.py (387 pass whole folder w/ #650) | Dev 2025-26 vs DK: spread MAE DK 8.846 vs v2.3 8.863; totals DK 13.354 vs v2.3 13.373; ML Brier DK 0.1870 vs v2.2 0.1937 (Grok #57 7368064223). Not better than DK. XB1 cross-book: REJECT. |  |  |
| CBB | game | total | FROZEN_PROD + CHALLENGER(rejected) | models/cbb/sportsedge_cbb_model.py (pinned f02dd29e), cbbd_paper_card.py, cbb_pricing.py, cbb_run_it.py | models/cbb/test_*.py | Dev 2025-26 vs DK: spread MAE DK 8.846 vs v2.3 8.863; totals DK 13.354 vs v2.3 13.373; ML Brier DK 0.1870 vs v2.2 0.1937 (Grok #57 7368064223). Not better than DK. T1-T4 rejected; XB1 REJECT. |  |  |
| CBB | game | moneyline | FROZEN_PROD + CHALLENGER(T4 safety only) | models/cbb/sportsedge_cbb_model.py (pinned f02dd29e), cbbd_paper_card.py, cbb_pricing.py, cbb_run_it.py; #617/#637 lineage fixes open | test_cbb_ml_anchor.py | Every v2.2 EV bucket loses; T4 shrink-to-market passes safety only. |  |  |
| CBB | period | 1H spread/total | RESEARCH + CHALLENGER(XB1 rejected) | sportsedge_cbb_model.py h1_* (SD_H1 8.0, H1_FRAC .47); sportsedge/markets/test_cbb_real_halves.py; #581 | test_cbb_real_halves.py | DK beats independent 1H model both seasons (cbb_market_specific); XB1 1H REJECT (spread ROI -5.6% CI [-9.1,-2.1]). |  |  |
| CBB | period | 1H moneyline / 2H | MISSING | - | - | - | DK 1H ML history not in free data | capture DK 1H ML forward |
| CBB | team | team totals | RESEARCH | cbb_pricing.py LADDER TT_HOME/TT_AWAY | models/cbb tests | Implied-TT MAE: DK 7.739 vs model 8.061 (2024-25). | no DK team-total history (JDSB has none) | forward capture |
| CBB | alt | alt spread/total ladders | RESEARCH | cbb_pricing.py LADDER_MARKETS | models/cbb tests | No OOS evidence. | no alt-line history |  |
| CBB | props | pts/reb/ast/3PM | RESEARCH (legacy) | sportsedge_cbb_model.py PROP_* (untested starting values); research/props_candidates_20261115 | test_cbb.py synthetic | No OOS evidence vs any book. | no free CBB prop line history | forward DK prop capture + hoopR player box (PR #649 adapter) |
| CFB | game | spread | FROZEN_PROD (uncalibrated) + RESEARCH | models/cfb/sportsedge_cfb_model.py (pinned a07f4cd4), cfb_run_it.py, cfb_paper_card.py; #618 independent baseline (open) | models/cfb/test_*.py | No OOS win vs DK on main. | cfbfastR 821k lines = untimed archives, not verified closes | challenger on CFBD timestamped lines (CFBD key in Actions secrets) |
| CFB | game | total | FROZEN_PROD (uncalibrated) | models/cfb/sportsedge_cfb_model.py (pinned a07f4cd4), cfb_run_it.py, cfb_paper_card.py | models/cfb/test_*.py | None. | as above |  |
| CFB | game | moneyline | FROZEN_PROD (uncalibrated) | models/cfb/sportsedge_cfb_model.py (pinned a07f4cd4), cfb_run_it.py, cfb_paper_card.py | models/cfb/test_*.py | None. |  |  |
| CFB | period | 1H spread/total | RESEARCH | sportsedge_cfb_model.py 1H = 0.5 x full | test_cfb_model.py | None (mechanical scaling). | no free 1H line history |  |
| CFB | period | quarters | MISSING | - | - | - |  |  |
| CFB | team | team totals | RESEARCH | sportsedge_cfb_model.py TT (SD 11) | test_cfb_model.py | None. |  |  |
| CFB | props | pass/rush/rec yds, receptions | RESEARCH | sportsedge_cfb_model.py props; #558/#562/#565/#573/#610/#626 open | test_cfb_grade_prop_side.py etc. | Variance walk-forward only (#573), no market comparison. | no free CFB prop line history | forward DK capture |
| CFB | props | TDs (anytime) | MISSING | - | - | - |  |  |
| NFL | game | spread/total/ML | FROZEN_PROD (LOCKED) | models/nfl/runit_nfl.py, game_model_r2/, epa_ridge_pit.py, score_walkforward_pit.py | models/nfl/test_*.py | nfl/audit/AUDIT_NFL_2026-11-15.md; #616 independent benchmark open. NFL LOCKED (audit only, no edits to locked models). Challengers allowed as new files. |  |  |
| NFL | period | 1H/quarters | RESEARCH | sportsedge/markets/period_share_*.py | test_period_share_*.py | Train-only period shares; no market comparison. |  |  |
| NFL | team | team totals | RESEARCH | runit_nfl.py | tests | None. |  |  |
| NFL | props | pass/rush/rec yds, receptions, pass TDs, rush+rec | FROZEN_PROD (LOCKED) + RESEARCH | models/nfl/props_p1/props_model.py, runit_ledger.py PROP_MARKETS; #571/#575/#592-#608 open | test_runit_ledger.py, test_prop_baseline_compare.py | props_p1/backtest_2025_2026.json (projection-only). NFL LOCKED (audit only, no edits to locked models). Challengers allowed as new files. |  |  |
| NFL | props | anytime TD | RESEARCH | sportsedge/markets/nfl_td_shares.py | tests | None vs market. |  |  |
| NFL | dfs | showdown | RESEARCH | models/nfl_dfs/* | models/nfl_dfs/test_*.py | None vs market. |  |  |
| MLB | game | moneyline/run line/total | FROZEN_PROD (uncalibrated) | models/mlb/sportsedge_mlb_model.py (pinned bdedf10c, all weights untested) | models/mlb/test_*.py | None. | no free timestamped MLB line history found yet | forward capture via ODDS_API_KEY Actions secret |
| MLB | period | F5 ML/total, NRFI/YRFI | FROZEN_PROD (uncalibrated) + RESEARCH | models/mlb/sportsedge_mlb_model.py (pinned bdedf10c, all weights untested); shared_inning_sim.py | test_shared_inning_sim.py | None. |  |  |
| MLB | team | team totals | FROZEN_PROD (uncalibrated) | models/mlb/sportsedge_mlb_model.py (pinned bdedf10c, all weights untested) | tests | None. |  |  |
| MLB | props | pitcher strikeouts | CHALLENGER K1 (PASS vs baselines; no market test) | research/proj_challengers/mlb_pitcher_k/k1.py (new) | research/proj_challengers/tests/test_k1.py | K1 test 2025+2026 (9,718 starts): MAE 1.819 vs B0 1.896 (CI of diff [-0.094,-0.059]); log loss better at all 5 lines; calibration slope 0.97. | no free K prop line history | forward DK K-prop capture, then pre-registered market test |
| MLB | props | pitcher outs | FROZEN_PROD (uncalibrated) | models/mlb/sportsedge_mlb_model.py (pinned bdedf10c, all weights untested) | tests | None. |  | K1-style BF model already estimates outs; next challenger |
| MLB | props | batter hits / total bases / HR | FROZEN_PROD (uncalibrated) | models/mlb/sportsedge_mlb_model.py (pinned bdedf10c, all weights untested) | tests | None. |  | statcast PA-level challenger (next) |
| MLB | props | RBI/runs/SB/walks | MISSING | - | - | - |  |  |
| PGA | tournament | outright / top-N / make cut | RESEARCH | models/pga/tournament_sim.py (pinned), market_preflight.py; Hero card on #646 | models/pga/test_*.py | Hero 2026 card only (OTIS attested for that card); no multi-event OOS. |  |  |
| PGA | tournament | matchups / 3-balls | RESEARCH (diagnostic only; Nov 19 ruling) | models/pga/tournament_sim.py (pinned), market_preflight.py; Hero card on #646 | tests | Paper diagnostics only. |  |  |
| PGA | round | first-round leader / R1 top-N | RESEARCH | #646 Hero extension | #646 tests | Hero card only. |  |  |
| NBA | all | all markets and props | OUT_OF_SCOPE (owner, Dec 2 2026: NBA/NHL dropped; files left untouched) | models/nba/* (untouched) | - | - |  |  |
| NHL | all | all markets and props | OUT_OF_SCOPE (owner, Dec 2 2026: NBA/NHL dropped; files left untouched) | models/nhl/* (untouched) | - | - |  |  |
