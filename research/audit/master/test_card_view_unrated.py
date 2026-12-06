"""card_view must not show stars/flames for unvalidated rows (Isaac, Nov 28: remove until validated).

run_gates always tags rows RESEARCH_ONLY_NO_INDEPENDENT_ATTESTATION, so no row
from this helper is validated; stars/flames would present raw EV as confidence.
"""
from datetime import datetime, timedelta, timezone

from research.audit.master import pipeline


def _result():
    now = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)
    cand = {"pred_id": "p1", "game_id": "G1", "market": "TOTAL", "side": "OVER", "odds": 150,
            "model_prob": 0.60, "prob_sd": 0.0,
            "odds_ts": (now - timedelta(minutes=5)).isoformat(),
            "kickoff_ts": (now + timedelta(hours=3)).isoformat(),
            "pred_ts": (now - timedelta(minutes=10)).isoformat()}
    res = pipeline.run_gates([cand], now=now)
    rows = res["candidates"] or res["blocked"]
    return {"candidates": rows, "blocked": []}


def test_internal_stars_still_computed_for_research():
    r = _result()["candidates"][0]
    assert r["stars"] >= 4  # high raw EV: would have earned a flame before


def test_card_rows_have_no_stars_or_flames():
    for row in pipeline.card_view(_result()):
        assert row["stars"] is None
        assert row["flame"] is False
        assert row["rating"] == "UNRATED"


def test_card_rows_keep_ev_and_rank():
    row = pipeline.card_view(_result())[0]
    assert row["rank"] == 1 and row["ev_pct"] > 0 and row["approved_stake_u"] == 0
