"""Unit tests on synthetic data (no private data needed)."""
import os, sys, json, math, tempfile, collections
from datetime import date, timedelta
import numpy as np
import pytest
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..")))
from research.eval_harness import guard, splits, bootstrap, metrics as M, buckets, records, evaluate as E, report
from research.eval_harness.adapters.base import Adapter


def test_guard_refuses_cbb_spent_holdout_dates_and_windows():
    for d in (date(2026, 11, 10), "2026-11-20", "2026-12-01T23:00Z"):
        with pytest.raises(guard.SpentHoldoutError):
            guard.assert_no_spent_holdout("CBB", [date(2026, 3, 1), d])
    assert guard.assert_no_spent_holdout("CBB", [date(2026, 11, 9), date(2026, 12, 2)]) == 2
    assert guard.assert_no_spent_holdout("CFB", [date(2026, 11, 20)]) == 1  # holdout is CBB-specific
    with pytest.raises(guard.SpentHoldoutError):
        guard.assert_window_clear("cbb", "2026-11-01", "2026-11-10")
    guard.assert_window_clear("CBB", "2024-11-01", "2026-11-09")


def test_walk_forward_is_chronological_and_respects_min_train():
    days = [date(2025, 1, 1) + timedelta(days=i // 3) for i in range(300)]
    sp = list(splits.walk_forward(days, "weekly", min_train=30))
    assert splits.check_chronological(sp, days)
    assert all(len(tr) >= 30 for _, tr, _ in sp)
    covered = sorted(j for _, _, te in sp for j in te)
    assert covered == sorted(set(covered))  # every test row appears once
    m = splits.refit_dates(days, "monthly")
    assert [d.month for d in m] == [1, 2, 3, 4]


def test_dayblock_matches_list_based_bootstrap_exactly():
    rng = np.random.default_rng(1)
    days = [date(2025, 1, 1) + timedelta(days=int(k)) for k in rng.integers(0, 40, 500)]
    v = rng.normal(size=500)
    bs = bootstrap.DayBlock(days, reps=300)
    by = collections.defaultdict(list)
    for d, x in zip(days, v): by[d].append(x)
    a = bootstrap.ci(bs.mean(v), 6); b = bootstrap.ci_list_based(by, np.mean, reps=300, nd=6)
    assert a == b


def test_metrics_basic_values():
    assert abs(M.novig(-110, -110) - 0.5) < 1e-12
    assert abs(M.novig(-200, 170) - (2 / 3) / ((2 / 3) + 100 / 270)) < 1e-12
    assert M.payout(150) == 1.5 and abs(M.payout(-125) - 0.8) < 1e-12
    assert abs(M.ev(0.5, 100)) < 1e-12
    assert abs(M.logloss([0.5], [1])[0] - math.log(2)) < 1e-12
    assert M.brier([0.25], [1])[0] == 0.5625
    u = np.random.default_rng(0).random(200000)
    assert M.tce(u) < 0.002  # uniform PIT is tail-calibrated
    assert M.tce(np.clip(u * 1.2 - 0.1, 0, 1)) > 0.01  # over-dispersed PIT is not
    assert M.calibration([0.1, 0.1, 0.9, 0.9], [0, 0, 1, 1])["ece"] == 0.1
    assert abs(M.clv(-110, 0.55) - (0.55 * 100 / 110 - 0.45)) < 1e-12


def test_buckets():
    assert buckets.ev_bucket(0.04) == "0-5%" and buckets.ev_bucket(0.25) == "20%+"
    assert buckets.odds_bucket(-300) == "<=-300" and buckets.odds_bucket(650) == "+600+" and buckets.odds_bucket(-110) == "-149..+149"
    assert buckets.prob_bucket(0.999) == "90-100%" and buckets.prob_bucket(0.05) == "0-10%"
    assert buckets.cbb_phase(date(2025, 12, 14), 2026) == "early(<Dec15)" and buckets.cbb_phase(date(2026, 2, 1), 2026) == "late(Feb1+)"


def _rec(**k):
    r = dict(sport="CBB", season=2026, game_id="1", date=date(2026, 1, 5), market="spread", book="draftkings", is_consensus=False,
             close_trust="asserted_close_untimed", actual=3, phase="mid")
    r.update(k); return r


def test_provenance_rules_never_label_consensus_as_draftkings():
    records.validate(_rec())
    with pytest.raises(records.ProvenanceError):
        records.validate(_rec(book="draftkings", is_consensus=True))
    with pytest.raises(records.ProvenanceError):
        records.validate(_rec(book="consensus:draftkings", is_consensus=True))
    with pytest.raises(records.ProvenanceError):
        records.validate(_rec(book="consensus:median", is_consensus=False))
    with pytest.raises(records.ProvenanceError):
        records.validate(_rec(close_trust="verified_close"))
    records.validate(_rec(book="consensus:teamrankings", is_consensus=True, close_trust="snapshot_pre_commence"))
    s = records.provenance_summary([_rec(), _rec(close_trust="snapshot_pre_commence")])
    assert {x["close_trust"]: x["development_grade"] for x in s} == {"asserted_close_untimed": False, "snapshot_pre_commence": True}


def test_evaluate_refuses_holdout_records():
    with pytest.raises(guard.SpentHoldoutError):
        E.check([_rec(date=date(2026, 11, 15))])


class _Toy(Adapter):
    sport = "CBB"; name = "toy"
    def games(self): return {"1": dict(season=2026, date=date(2026, 1, 5), phase="mid", margin=3, total=150, home_win=1.0)}
    def lines(self):
        b = dict(game_id="1", is_consensus=False, close_trust="asserted_close_untimed", market="spread", line=2.5, price_a=-110, price_b=-110)
        return [dict(b, book="draftkings"), dict(b, book="espn_bet", line=1.5)]
    def predictions(self): return {("1", "spread"): dict(point={"m": 4.0})}


def test_records_never_share_prediction_dicts():
    """regression (harness defect H1): per-line records once shared one prediction dict, so a per-book arm written for the
    second book silently overwrote the first book's value (v2.3 spread MAE 8.8634 instead of 8.8625)."""
    recs = _Toy().records()
    recs[1]["point"]["v23"] = 99.0
    assert "v23" not in recs[0]["point"]


def test_adapter_refuses_holdout_games():
    class Bad(_Toy):
        def games(self): return {"1": dict(season=2027, date=date(2026, 11, 20), phase="x", margin=1, total=1, home_win=1.0)}
    with pytest.raises(guard.SpentHoldoutError):
        Bad().records()


def test_evaluate_market_end_to_end_and_report_hashes():
    rng = np.random.default_rng(5); R = []
    for i in range(400):
        d = date(2025, 1, 1) + timedelta(days=i // 8); mu = rng.normal(0, 8); act = mu + rng.normal(0, 10); line = mu + rng.normal(0, 1)
        p = 1 - 0.5 * (1 + math.erf((line + 0.5 - mu) / (10 * math.sqrt(2))))
        R.append(_rec(game_id=str(i), date=d, line=round(line * 2) / 2, actual=round(act), price_a=-110, price_b=-110, point={"m": mu}, prob={"m": p},
                      phase="x", fav_a=line > 0, fav_b=line <= 0))
    out = E.evaluate_market(R, point_arms=("m",), prob_arms=("m",), bet_arms=("m",))
    assert out["point"]["all"]["n"] == 400 and "m_minus_market_ci95" in out["point"]["all"]
    assert out["prob"]["all"]["n"] <= 400 and "m_minus_q_logloss_ci95" in out["prob"]["all"]
    b = out["betting_m"]
    assert b["all"]["n"] == sum(v["n"] for v in b["by_ev"].values()) == sum(v["n"] for v in b["fav_dog"].values())
    with tempfile.TemporaryDirectory() as t:
        jp, mp, meta = report.write(t, "x", {"a": 1}, {"seg": out})
        assert meta["config_sha256"] == report.config_hash({"a": 1}) != report.config_hash({"a": 2})
        assert json.load(open(jp))["meta"]["label"].startswith("PAPER / 0u / NON_COUNTED")
        assert "config sha256" in open(mp).read()


def test_no_confidence_interval_with_too_few_day_clusters():
    """regression (harness defect H2): a day-block CI over 3-4 game days gave nonsense like ROI 0.20 with CI [0.10, 1.15]."""
    R = []
    for i in range(60):
        d = date(2026, 10, 22 + i % 3)
        R.append(_rec(sport="CFB", game_id=str(i), date=d, line=0.5, actual=(-1) ** i * 3, price_a=-110, price_b=-110, point={"m": 1.0}, prob={"m": 0.6}))
    out = E.evaluate_market(R, point_arms=("m",), prob_arms=("m",), bet_arms=("m",))
    assert out["n_day_clusters"] == 3
    assert "m_minus_market_ci95" not in out["point"]["all"] and "m_minus_q_logloss_ci95" not in out["prob"]["all"]
    assert out["betting_m"]["all"]["roi_ci95"] is None
