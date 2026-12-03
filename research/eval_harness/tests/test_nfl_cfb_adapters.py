import os, sys, datetime as dt
import pytest
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..")))
from research.eval_harness.adapters import nfl as N, cfb as C


@pytest.mark.skipif(not os.path.exists(f"{N.RAW}/games.parquet"), reason="archangel NFL data not present")
def test_nfl_consensus_only_and_point_in_time():
    a = N.NFLAdapter(); recs = a.records()
    assert recs and all(r["book"] == "consensus:teamrankings" and r["is_consensus"] and r["close_trust"] == "snapshot_pre_commence" for r in recs)
    P = a.predictions(); b = N.NFLAdapter(); cut = dt.date(2021, 1, 1)
    m = b.g.d > cut; b.g.loc[m, "away_score"] = b.g.loc[m, "away_score"] + 30
    P2 = b.predictions(); ids = {f"NFL:{i}" for i in a.g[a.g.d <= cut].game_id}
    assert all(v == P2[k] for k, v in P.items() if k[0] in ids)


@pytest.mark.skipif(not os.path.isdir(C.CACHE), reason="CFB ESPN results cache not present")
def test_cfb_lines_are_untimed_and_never_dev_grade():
    from research.eval_harness.records import DEV_GRADE
    recs = C.CFBAdapter().records()
    assert recs and all(r["close_trust"] == "asserted_close_untimed" and r["close_trust"] not in DEV_GRADE for r in recs)
    assert {r["book"] for r in recs} <= {"draftkings", "espn_bet"}


def test_sbro_nba_nhl_untimed_unattributed_never_dev_grade():
    from research.eval_harness.adapters import sbro as S
    from research.eval_harness.records import DEV_GRADE
    if not os.path.exists(f"{S.RAW}/nba_archive_10Y.json"):
        pytest.skip("SBRO mirror not present")
    for sp in ("NBA", "NHL"):
        recs = S.SBROAdapter(sp).records()
        assert recs and all(r["book"] == "unattributed:sbro" and r["close_trust"] not in DEV_GRADE and not r["is_consensus"] for r in recs)
