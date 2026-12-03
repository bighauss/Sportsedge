"""Baseline market-vs-naive-model evaluations for non-CBB sports through the harness (PAPER / 0u / NON_COUNTED)."""
import os, sys
H = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.dirname(os.path.dirname(H)))
from research.eval_harness.evaluate import evaluate_market
from research.eval_harness import report


def mlb():
    from research.eval_harness.adapters.mlb import MLBAdapter, K, HFA, REG, ALPHA
    recs = MLBAdapter(books=("consensus:teamrankings", "draftkings", "draftkings_(old)")).records()
    segs = {"consensus_tr_2019_2023_DEV": lambda r: r["book"] == "consensus:teamrankings" and 2019 <= r["season"] <= 2023,
            "draftkings_old_2021_2023_NONDEV": lambda r: r["book"] == "draftkings_(old)" and 2021 <= r["season"] <= 2023,
            "draftkings_2026_NONDEV": lambda r: r["book"] == "draftkings" and r["season"] == 2026}
    res = {}
    for s, f in segs.items():
        S = [r for r in recs if f(r)]
        res[f"{s}_moneyline"] = evaluate_market([r for r in S if r["market"] == "moneyline"], prob_arms=("elo",), bet_arms=("elo",))
        res[f"{s}_total"] = evaluate_market([r for r in S if r["market"] == "total"], point_arms=("ewma",), prob_arms=("ewma",), bet_arms=("ewma",))
    cfg = dict(sport="MLB", adapter="mlb_archangel_naive", naive=dict(K=K, HFA=HFA, season_regression=REG, ewma_alpha=ALPHA, tuned=False),
               burn_in="2018 season (Elo/EWMA warm-up; not scored)", bootstrap=dict(kind="day_block", reps=2000, seed=20261202))
    return cfg, res


def cfb():
    from research.eval_harness.adapters.cfb import CFBAdapter, K, HFA, PPE, SD, REG
    ad = CFBAdapter(); recs = ad.records(); res = {}
    for bk, season in (("draftkings", 2026), ("espn_bet", 2025)):
        S = [r for r in recs if r["book"] == bk and r["season"] == season]
        res[f"{bk}_{season}_spread_NONDEV_TINY"] = evaluate_market([r for r in S if r["market"] == "spread"], point_arms=("elo",), prob_arms=("elo",), bet_arms=("elo",))
        res[f"{bk}_{season}_moneyline_NONDEV_TINY"] = evaluate_market([r for r in S if r["market"] == "moneyline"], prob_arms=("elo",), bet_arms=("elo",))
    res["coverage"] = dict(final_fbs_games_with_results=len(ad.G), line_records=len(recs),
                           verdict="NOT SUPPORTED for development: only ~100 games with asserted (untimed) ESPN closes; no free DK CFB history")
    cfg = dict(sport="CFB", adapter="cfb_espn_naive", naive=dict(K=K, HFA=HFA, pts_per_elo=PPE, sd=SD, season_regression=REG, tuned=False),
               results_source="ESPN FBS scoreboards 2023-2026", bootstrap=dict(kind="day_block", reps=2000, seed=20261202))
    return cfg, res


def nfl():
    from research.eval_harness.adapters.nfl import NFLAdapter, K, HFA, PPE, SD, REG
    recs = NFLAdapter().records(); res = {}
    S = [r for r in recs if 2018 <= r["season"] <= 2023]
    res["consensus_tr_2018_2023_DEV_spread"] = evaluate_market([r for r in S if r["market"] == "spread"], point_arms=("elo",), prob_arms=("elo",), bet_arms=("elo",))
    res["consensus_tr_2018_2023_DEV_moneyline"] = evaluate_market([r for r in S if r["market"] == "moneyline"], prob_arms=("elo",), bet_arms=("elo",))
    cfg = dict(sport="NFL", mode="AUDIT_ONLY (frozen NFL code untouched; naive Elo baseline only)", adapter="nfl_archangel_naive_audit",
               naive=dict(K=K, HFA=HFA, pts_per_elo=PPE, sd=SD, season_regression=REG, tuned=False), burn_in="2017 partial season",
               bootstrap=dict(kind="day_block", reps=2000, seed=20261202))
    return cfg, res


def nba_nhl():
    from research.eval_harness.adapters.sbro import SBROAdapter, PARAMS, REG
    res = {}
    for sp in ("NBA", "NHL"):
        recs = [r for r in SBROAdapter(sp).records() if r["season"] >= 2012]
        res[f"{sp}_sbro_2012_2022_moneyline_NONDEV"] = evaluate_market(recs, prob_arms=("elo",), bet_arms=("elo",))
    cfg = dict(sports=["NBA", "NHL"], adapter="sbro_naive", naive=dict(params=PARAMS, season_regression=REG, tuned=False), burn_in="2011 season",
               lines="unattributed SBRO close, untimed (NOT development-grade)", bootstrap=dict(kind="day_block", reps=2000, seed=20261202))
    return cfg, res


if __name__ == "__main__":
    out = sys.argv[2] if len(sys.argv) > 2 else os.path.join(H, "reports")
    which = sys.argv[1] if len(sys.argv) > 1 else "mlb"
    cfg, res = globals()[which]()
    print(report.write(out, f"{which}_baseline", cfg, res)[:2])
