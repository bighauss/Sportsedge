"""Run the standard CBB report (v2.2 / v2.3 checkpoint vs the same closing market) through the harness."""
import os, sys, json
H = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.dirname(os.path.dirname(H)))
from research.eval_harness.adapters.cbb import CBBAdapter, segments, DEFAULT_CACHE
from research.eval_harness.evaluate import evaluate_market
from research.eval_harness import report


def run(cache=DEFAULT_CACHE):
    ad = CBBAdapter(cache); recs = ad.records(); res = {}
    for sname, f in segments().items():
        S = [r for r in recs if f(r)]
        res[f"{sname}_spread"] = evaluate_market([r for r in S if r["market"] == "spread"], point_arms=("v22", "v23"), prob_arms=("v22",), bet_arms=("v22",))
        res[f"{sname}_total"] = evaluate_market([r for r in S if r["market"] == "total"], point_arms=("v22", "v23"), prob_arms=("v22",), bet_arms=("v22",))
        res[f"{sname}_moneyline"] = evaluate_market([r for r in S if r["market"] == "moneyline"], prob_arms=("v22",), bet_arms=("v22",), eps=1e-6)
    return res


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(H, "reports")
    res = run()
    cfg = dict(sport="CBB", adapter="cbb_v22_v23_dev", seasons=[2025, 2026], v22_config_hash="2470fd1462a07c3eecef0084e0f71eb9b78d270d10da09cecca96911a9216ac6",
               v23_config_hash="b2080bc56063a50872a2d994bd81956d918eb88cef2b5d15c970c998019499c2", v23_variant="full_lam200",
               bootstrap=dict(kind="day_block", reps=2000, seed=20261202), holdout_refused="2026-11-10..2026-12-01")
    print(report.write(out, "cbb_v22_v23_standard", cfg, res)[:2])
