import json
from pathlib import Path

import exposure_cap as E

HERE = Path(__file__).resolve().parent


def _rows():
    # game A has 4 rows, game B has 2; ranks interleave
    return [dict(rank=r, game=g, units=u) for r, g, u in
            [(1, "A", -1), (2, "B", 1), (3, "A", -1), (4, "A", 0.9), (5, "B", -1), (6, "A", -1)]]


def test_nothing_dropped_and_each_row_once():
    rows = _rows()
    for cap in (None, 1, 2, 3, 4, 10):
        ranked, demoted = E.apply_cap(rows, cap)
        assert sorted(r["rank"] for r in ranked + demoted) == [1, 2, 3, 4, 5, 6]


def test_keeps_best_ranked_per_game_and_demotes_rest():
    ranked, demoted = E.apply_cap(_rows(), 2)
    assert [r["rank"] for r in ranked] == [1, 2, 3, 5]
    assert [r["rank"] for r in demoted] == [4, 6]
    assert all(r["cap_section"] == E.DEMOTED for r in demoted)


def test_uncapped_is_identity_and_rank_order_kept():
    ranked, demoted = E.apply_cap(_rows(), None)
    assert demoted == [] and [r["rank"] for r in ranked] == [1, 2, 3, 4, 5, 6]


def test_full_record_unchanged_by_cap():
    res = E.recut(_rows())
    fulls = {v["full_record"]["units"] for v in res.values()}
    assert len(fulls) == 1


def test_dec4_card_reproduces_rockys_final_record():
    rows = [r for r in json.loads((HERE / "dec4_cbb_card_ranked_rows.json").read_text()) if r["section"] == "ranked"]
    assert len(rows) == 84 and len({r["rank"] for r in rows}) == 84
    res = E.recut(rows)
    assert res["uncapped"]["ranked"]["record"] == "36-48-0" and res["uncapped"]["ranked"]["units"] == -15.96
    assert res["cap_3"]["ranked"]["n"] + res["cap_3"]["unranked_exposure_cap"]["n"] == 84
    assert res["cap_3"]["ranked"]["worst_game_units"] == -3.0
