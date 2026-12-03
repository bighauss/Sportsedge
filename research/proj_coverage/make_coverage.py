"""Builds coverage.json + COVERAGE.md from the hand-audited table below (inventory of origin/main 145a048).
Status vocabulary: FROZEN_PROD (code-pinned in research/freezes, not to be edited), CHALLENGER (separate module with
walk-forward evidence), RESEARCH (code/tests exist, no out-of-sample market evidence), MISSING, OUT_OF_SCOPE.
No market is validated vs DraftKings; everything is PAPER / 0u / NON_COUNTED."""
import json, os

H = os.path.dirname(os.path.abspath(__file__))
OOS = "OUT_OF_SCOPE (owner, Dec 2 2026: NBA/NHL dropped; files left untouched)"
R = []


def row(sport, family, market, status, code, tests, evidence, data_gap="", next_step=""):
    R.append(dict(sport=sport, family=family, market=market, status=status, code=code, tests=tests,
                  evidence=evidence, data_gap=data_gap, next=next_step))


CBBM = "models/cbb/sportsedge_cbb_model.py (pinned f02dd29e), cbbd_paper_card.py, cbb_pricing.py, cbb_run_it.py"
EV_CBB = "Dev 2025-26 vs DK: spread MAE DK 8.846 vs v2.3 8.863; totals DK 13.354 vs v2.3 13.373; ML Brier DK 0.1870 vs v2.2 0.1937 (Grok #57 7368064223). Not better than DK."
row("CBB", "game", "spread", "FROZEN_PROD + CHALLENGER(v2.2/v2.3, XB1 rejected)", CBBM, "models/cbb/test_*.py (387 pass whole folder w/ #650)", EV_CBB + " XB1 cross-book: REJECT.")
row("CBB", "game", "total", "FROZEN_PROD + CHALLENGER(rejected)", CBBM, "models/cbb/test_*.py", EV_CBB + " T1-T4 rejected; XB1 REJECT.")
row("CBB", "game", "moneyline", "FROZEN_PROD + CHALLENGER(T4 safety only)", CBBM + "; #617/#637 lineage fixes open", "test_cbb_ml_anchor.py", "Every v2.2 EV bucket loses; T4 shrink-to-market passes safety only.")
row("CBB", "period", "1H spread/total", "RESEARCH + CHALLENGER(XB1 rejected)", "sportsedge_cbb_model.py h1_* (SD_H1 8.0, H1_FRAC .47); sportsedge/markets/test_cbb_real_halves.py; #581", "test_cbb_real_halves.py", "DK beats independent 1H model both seasons (cbb_market_specific); XB1 1H REJECT (spread ROI -5.6% CI [-9.1,-2.1]).")
row("CBB", "period", "1H moneyline / 2H", "MISSING", "-", "-", "-", "DK 1H ML history not in free data", "capture DK 1H ML forward")
row("CBB", "team", "team totals", "RESEARCH + CHALLENGER(TT1 rejected)", "cbb_pricing.py LADDER TT_HOME/TT_AWAY; research/proj_challengers/cbb_team_totals/tt1.py", "research/proj_challengers/tests/test_slice2.py", "TT1 (DK implied TT + shrunk skew): pooled 2024-26 RMSE 9.9902 vs 9.9947, CI [-0.0101, +0.0009] -> REJECT; bias 0.39 -> 0.07.", "no DK team-total price history", "forward capture (research/proj_capture)")
row("CBB", "alt", "alt spread/total ladders", "RESEARCH", "cbb_pricing.py LADDER_MARKETS", "models/cbb tests", "No OOS evidence.", "no alt-line history")
row("CBB", "props", "pts/reb/ast/3PM", "RESEARCH (legacy)", "sportsedge_cbb_model.py PROP_* (untested starting values); research/props_candidates_20261115", "test_cbb.py synthetic", "No OOS evidence vs any book.", "no free CBB prop line history", "forward DK prop capture + hoopR player box (PR #649 adapter)")
CFBM = "models/cfb/sportsedge_cfb_model.py (pinned a07f4cd4), cfb_run_it.py, cfb_paper_card.py"
row("CFB", "game", "spread", "FROZEN_PROD (uncalibrated) + RESEARCH", CFBM + "; #618 independent baseline (open)", "models/cfb/test_*.py", "No OOS win vs DK on main. Challenger BLOCKED: only 68 timestamped games (research/proj_challengers/cfb_lines/BLOCKED.md).", "cfbfastR/CFBD lines untimed; one 68-game timestamped week", "forward DK capture (research/proj_capture, needs owner quota OK)")
row("CFB", "game", "total", "FROZEN_PROD (uncalibrated)", CFBM, "models/cfb/test_*.py", "None.", "as above")
row("CFB", "game", "moneyline", "FROZEN_PROD (uncalibrated)", CFBM, "models/cfb/test_*.py", "None.")
row("CFB", "period", "1H spread/total", "RESEARCH", "sportsedge_cfb_model.py 1H = 0.5 x full", "test_cfb_model.py", "None (mechanical scaling).", "no free 1H line history")
row("CFB", "period", "quarters", "MISSING", "-", "-", "-")
row("CFB", "team", "team totals", "RESEARCH", "sportsedge_cfb_model.py TT (SD 11)", "test_cfb_model.py", "None.")
row("CFB", "props", "pass/rush/rec yds, receptions", "RESEARCH", "sportsedge_cfb_model.py props; #558/#562/#565/#573/#610/#626 open", "test_cfb_grade_prop_side.py etc.", "Variance walk-forward only (#573), no market comparison.", "no free CFB prop line history", "forward DK capture")
row("CFB", "props", "TDs (anytime)", "MISSING", "-", "-", "-")
NFLL = "NFL LOCKED (audit only, no edits to locked models). Challengers allowed as new files."
row("NFL", "game", "spread/total/ML", "FROZEN_PROD (LOCKED)", "models/nfl/runit_nfl.py, game_model_r2/, epa_ridge_pit.py, score_walkforward_pit.py", "models/nfl/test_*.py", "nfl/audit/AUDIT_NFL_2026-11-15.md; #616 independent benchmark open. " + NFLL)
row("NFL", "period", "1H/quarters", "RESEARCH", "sportsedge/markets/period_share_*.py", "test_period_share_*.py", "Train-only period shares; no market comparison.")
row("NFL", "team", "team totals", "RESEARCH", "runit_nfl.py", "tests", "None.")
row("NFL", "props", "pass/rush/rec yds, receptions, pass TDs, rush+rec", "FROZEN_PROD (LOCKED) + RESEARCH", "models/nfl/props_p1/props_model.py, runit_ledger.py PROP_MARKETS; #571/#575/#592-#608 open", "test_runit_ledger.py, test_prop_baseline_compare.py", "props_p1/backtest_2025_2026.json (projection-only). NP1 challenger REJECT (P1 better MAE). NP2 (P1 means + prop-eligible ratio distribution) fixes P(over) level: DK-pair log loss 0.746 vs P1 0.913 (CI [-0.217,-0.117]) but still loses to DK 0.694 -> no edge; P1 audit A1-A5 in research/proj_challengers/nfl_props/NFL_LOCKED_P1_AUDIT.md. " + NFLL)
row("NFL", "props", "anytime TD", "RESEARCH", "sportsedge/markets/nfl_td_shares.py", "tests", "None vs market.")
row("NFL", "dfs", "showdown", "RESEARCH", "models/nfl_dfs/*", "models/nfl_dfs/test_*.py", "None vs market.")
MLBM = "models/mlb/sportsedge_mlb_model.py (pinned bdedf10c, all weights untested)"
row("MLB", "game", "moneyline/run line/total", "FROZEN_PROD (uncalibrated)", MLBM, "models/mlb/test_*.py", "None.", "no free timestamped MLB line history found yet", "forward capture via ODDS_API_KEY Actions secret")
row("MLB", "period", "F5 ML/total, NRFI/YRFI", "FROZEN_PROD (uncalibrated) + RESEARCH", MLBM + "; shared_inning_sim.py", "test_shared_inning_sim.py", "None.")
row("MLB", "team", "team totals", "FROZEN_PROD (uncalibrated)", MLBM, "tests", "None.")
row("MLB", "props", "pitcher strikeouts", "CHALLENGER K1 (PASS vs baselines; FAILS vs DK)", "research/proj_challengers/mlb_pitcher_k/k1.py (new)", "research/proj_challengers/tests/test_k1.py", "K1 test 2025+2026: MAE 1.819 vs B0 1.896. MK1 vs DK closes Sep 15-27 2026 (307): log loss 0.740 vs DK 0.686 -> REJECT. MA1 DK-anchored: -0.0014 [-0.0032, +0.0000], beta negative -> REJECT (null).", "14 days of DK props only", "forward capture of pitcher_strikeouts")
row("MLB", "props", "pitcher outs", "FROZEN_PROD (uncalibrated) + CHALLENGER(O1 rejected)", MLBM + "; research/proj_challengers/mlb_batter_outs/hb1.py", "test_slice2.py", "O1 pooled MAE 2.979 vs B0 2.993, CI [-0.044, +0.017]; 2026 worse; calib slope 1.12 -> REJECT.", "no DK outs history", "")
row("MLB", "props", "batter hits / total bases", "CHALLENGER HB1 (PASS vs baselines; FAILS vs DK)", "research/proj_challengers/mlb_batter_outs/hb1.py (new)", "test_slice2.py", "HB1 hits MAE 0.6854 vs 0.7024 (pitcher term dropped), TB 1.3447 vs 1.3638, slopes 0.96. MK1 vs DK (hits 2,996 / TB 704): log loss worse, ROI -5.2% / -4.1%. MA1 DK-anchored: no gain (pooled CI [-0.0006, +0.0003]).", "14 days of DK props", "forward capture")
row("MLB", "props", "RBI/runs/SB/walks", "MISSING", "-", "-", "-")
PGAM = "models/pga/tournament_sim.py (pinned), market_preflight.py; Hero card on #646"
row("PGA", "tournament", "outright / top-N / make cut", "RESEARCH", PGAM, "models/pga/test_*.py", "Hero 2026 card only (OTIS attested for that card); no multi-event OOS.")
row("PGA", "tournament", "matchups / 3-balls", "RESEARCH (diagnostic only; Nov 19 ruling)", PGAM, "tests", "Paper diagnostics only.")
row("PGA", "round", "first-round leader / R1 top-N", "RESEARCH", "#646 Hero extension", "#646 tests", "Hero card only.")
for s in ("NBA", "NHL"):
    row(s, "all", "all markets and props", OOS, f"models/{s.lower()}/* (untouched)", "-", "-")


def main():
    json.dump(dict(schema="proj-coverage-v1", base="origin/main 145a0487", status="PAPER / 0u / NON_COUNTED",
                   rows=R), open(os.path.join(H, "coverage.json"), "w"), indent=1)
    L = ["# SportsEdge projection coverage map (origin/main 145a0487, Dec 3 2026 CT)", "",
         "PAPER / 0u / NON_COUNTED. No market below is proven better than DraftKings out of sample. "
         "Scope per owner (Dec 2): CBB, CFB, NFL (locked models audit-only; new challengers allowed), MLB, PGA (maintained). "
         "NBA/NHL out of scope.", "",
         "| Sport | Family | Market | Status | Code | Tests | Evidence | Data gap | Next |", "|---|---|---|---|---|---|---|---|---|"]
    for r in R:
        L.append("| " + " | ".join(str(r[k]).replace("|", "/") for k in ("sport", "family", "market", "status", "code", "tests", "evidence", "data_gap", "next")) + " |")
    open(os.path.join(H, "COVERAGE.md"), "w").write("\n".join(L) + "\n")


if __name__ == "__main__":
    main()
