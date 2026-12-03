import os, sys
import pytest
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..")))
from research.eval_harness.adapters import mlb as M
need = pytest.mark.skipif(not os.path.exists(f"{M.RAW}/games.parquet"), reason="archangel MLB data not present")


@need
def test_mlb_provenance_labels_and_point_in_time():
    a = M.MLBAdapter(seasons=range(2018, 2020), books=("consensus:teamrankings",))
    recs = a.records()
    assert recs and all(r["book"] == "consensus:teamrankings" and r["is_consensus"] and r["close_trust"] == "snapshot_pre_commence" for r in recs)
    assert not any("draftkings" in r["book"] for r in recs)
    P = a.predictions()
    # perturb every result after 2019-06-01: predictions on/before that date must not change (no lookahead)
    import datetime as dt
    cut = dt.date(2019, 6, 1); b = M.MLBAdapter(seasons=range(2018, 2020), books=())
    m = b.g.d > cut
    b.g.loc[m, "home_score"] = b.g.loc[m, "home_score"] + 7
    P2 = b.predictions()
    ids = set(f"MLB:{i}" for i in a.g[a.g.d <= cut].game_id)
    for k, v in P.items():
        if k[0] in ids:
            assert v == P2[k]


@need
def test_mlb_dk_rows_are_marked_non_development_grade():
    a = M.MLBAdapter(seasons=(2026,), books=("draftkings",))
    recs = a.records()
    assert recs and all(r["book"] == "draftkings" and not r["is_consensus"] and r["close_trust"] == "archived_final_untimed" for r in recs)
