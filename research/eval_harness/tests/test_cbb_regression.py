"""Regression: the harness must reproduce the committed headline numbers of every CBB experiment from row-level predictions,
using its own metrics + bootstrap. Needs the local dev table / player data (not committed: licence); skipped if absent."""
import os, sys, json
import pytest
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..")))
R = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
CACHE = "/workspace/cbb_audit_grok/tab_v22_dev.pkl"; DATA = "/workspace/cbb_audit_grok/games_v22.jsonl"
JDSB = "/workspace/odds_registry/odds_data/normalized/jdsb123_ncaam_oddsapi.parquet"; PD = "/workspace/cbb_audit_grok/player_data"
need = pytest.mark.skipif(not os.path.exists(CACHE), reason="local CBB dev table not present")
J = lambda p: json.load(open(os.path.join(R, p)))


def close(a, b, tol):
    if isinstance(b, list): return all(abs(x - y) <= tol for x, y in zip(a, b))
    return abs(a - b) <= tol


@pytest.fixture(scope="module")
def tab():
    from research.eval_harness.adapters.cbb import load_tab
    return load_tab(CACHE)


@need
def test_breakdown_v22_v23_vs_dk_reproduced(tab):
    from research.eval_harness.adapters.cbb import CBBAdapter, segments
    from research.eval_harness.evaluate import evaluate_market
    ref = J("cbb_breakdown/results/breakdown_dev.json"); recs = CBBAdapter(tab=tab).records()
    for s, f in segments().items():
        S = [r for r in recs if f(r)]
        for m in ("spread", "total"):
            out = evaluate_market([r for r in S if r["market"] == m], point_arms=("v22", "v23"), prob_arms=("v22",), bet_arms=("v22",))
            assert out["point"]["all"] == ref[s][m]["all"]
            for p, blk in ref[s][m]["by_phase"].items(): assert out["point"]["by_phase"][p] == blk
        sp = evaluate_market([r for r in S if r["market"] == "spread"], point_arms=("v22", "v23"), prob_arms=("v22",), bet_arms=("v22",))["betting_v22"]
        for b, blk in ref[s]["spread"]["v22_ats_by_ev"].items():
            assert {k: sp["by_ev"][b][k] for k in ("n", "win_rate", "roi", "roi_ci95", "model_p")} == {k: blk[k] for k in ("n", "win_rate", "roi", "roi_ci95", "model_p")}
        ml = evaluate_market([r for r in S if r["market"] == "moneyline"], prob_arms=("v22",), bet_arms=("v22",), eps=1e-6)
        a = ref[s]["moneyline"]["all"]
        assert ml["prob"]["all"]["n"] == a["n"] and round(ml["prob"]["all"]["v22_brier"], 4) == a["model_brier"] and round(ml["prob"]["all"]["q_brier"], 4) == a["market_brier"]
        for k, blk in ref[s]["moneyline"]["v22_by_odds"].items():
            assert {x: ml["betting_v22"]["by_odds"][k].get(x) for x in ("n", "roi", "roi_ci95", "market_novig_p")} == {x: blk.get(x) for x in ("n", "roi", "roi_ci95", "market_novig_p")}
    # headline numbers quoted in reports
    dk = ref["DK_2025_26"]["spread"]["all"]
    assert (dk["n"], dk["market_mae"], dk["v22_mae"], dk["v23_mae"]) == (4621, 8.8456, 9.1773, 8.8625)


@need
def test_t1_t2_totals_reproduced(tab):
    from research.eval_harness.experiments_cbb import t1_t2
    h = t1_t2(tab); t2 = J("cbb_totals_ot/results/t2_t1b_totals_dev.json"); t1 = J("cbb_totals_skew/results/t1_totals_skew_dev.json")
    n = 0
    for s, o in h.items():
        for k, v in o.items():
            for ref in (t2[s], t1.get(s, {})):
                if k in ref and not isinstance(v, dict):
                    assert close(v, ref[k], 1.1e-5 if ("logloss" in k or "brier" in k) else 1.1e-4), (s, k, v, ref[k]); n += 1
    assert n > 200
    s1 = h["S1_2526_DK_dec15+"]
    assert (s1["DK_logloss"], s1["NORMAL_logloss"], s1["SKEW_logloss"], s1["V23_SKEW_logloss"], s1["V23_OTMIX_logloss"]) == (0.69313, 0.70955, 0.70861, 0.69266, 0.69351)
    assert s1["V23_SKEW_minus_DK_logloss_ci95"] == [-0.00161, 0.00068]


@need
@pytest.mark.skipif(not os.path.exists(JDSB), reason="JDSB DK 1H snapshot not present")
def test_t3_h1_variance_reproduced(tab):
    from research.eval_harness.experiments_cbb import t3
    h = t3(tab); ref = J("cbb_h1_variance/results/t3_h1_variance_dev.json")
    for s, o in h.items():
        for k, v in o.items():
            if k in ref[s]: assert close(v, ref[s][k], 1.1e-5 if ("logloss" in k or "brier" in k) else 1.1e-4), (s, k)
    p1 = h["P1_2425_DK_h1_dec15+_total"]
    assert (p1["n"], p1["SQRT_logloss"], p1["CAL_logloss"]) == (1582, 0.70271, 0.70553)
    assert h["P2_2526_DK_h1_to_2026-01-06_total"]["n"] == 0  # no 2025-26 1H prices


@need
def test_t4_ml_suppression_reproduced(tab):
    from research.eval_harness.experiments_cbb import t4
    h = t4(tab); ref = J("cbb_ml_suppression/results/t4_ml_suppression_dev.json")
    for s, o in h.items():
        for k in ("p_logloss", "p_used_logloss", "q_logloss", "p_brier", "p_used_brier", "q_brier", "raw_claimed_ev20_count", "retained_claimed_ev20_count",
                  "p_used_minus_q_logloss_ci95", "p_minus_q_logloss_ci95"):
            assert close(o[k], ref[s][k], 1.1e-4), (s, k)
        for b in ("raw_plays", "retained", "suppressed"):
            assert o[b]["n"] == ref[s][b]["n"] and close(o[b]["roi"], ref[s][b]["roi"], 1e-9) and close(o[b]["roi_ci95"], ref[s][b]["roi_ci95"], 1.1e-4)
    s1 = h["S1_2526_DK_dec15+"]
    assert (s1["retained_claimed_ev20_count"], s1["retained"]["n"], s1["suppressed"]["roi"]) == (0, 202, -0.1257)


@need
@pytest.mark.skipif(not (os.path.exists(DATA) and os.path.isdir(PD)), reason="player data / games file not present")
def test_e1_e5_ablations_reproduced():
    from research.eval_harness.experiments_cbb import e1_e5
    h = e1_e5(DATA, CACHE); ref = J("cbb_ablations_v24/results/ablations_e1_e5_dev.json")
    for ex, o in h.items():
        assert o["verdict"] == ref[ex]["verdict"] == "REJECT"
        for s, v in o.items():
            if s == "verdict": continue
            for k, x in v.items(): assert close(x, ref[ex][s][k], 1.1e-4), (ex, s, k)
    e1 = h["E1_margin"]["S1_2526_DK_dec15+"]
    assert (e1["E1_mae"], e1["B0_mae"], e1["DK_mae"]) == (8.7564, 8.7656, 8.7603)
