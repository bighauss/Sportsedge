"""Tests for the N3 shadow challenger (synthetic rows; no live provider data)."""
import argparse, datetime as dt, json, sys
from pathlib import Path
import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import n3_props as M  # noqa: E402


def test_edges_frozen_and_rule():
    assert set(M.N3_EDGES) == set(M.N3_MARKET.values())
    for s, e in M.N3_EDGES.items():
        assert e[0] == 0.0 and e[-1] == 1e9 and list(e) == sorted(e)
        assert len(e) - 1 == (5 if s in M.QB_ONLY else 10)
    assert M.edge_rule("attempts", list(range(1, 101))) == (0.0, 21, 41, 61, 81, 1e9)


def test_eligibility():
    assert M.eligible("passing_tds", "QB") and not M.eligible("passing_tds", "WR")
    assert M.eligible("rush_rec_yards", "RB") and not M.eligible("rush_rec_yards", "QB")
    assert M.eligible("anytime_td", "QB") and M.eligible("anytime_td", "TE")
    assert not M.eligible("anytime_td", "K") and not M.eligible("anytime_td", "LB")


def test_one_sided_td():
    assert M.one_sided_td({"market": "Anytime TD", "over_price": "+400", "under_price": ""})
    assert not M.one_sided_td({"market": "Anytime TD", "over_price": "+100", "under_price": "-135"})
    assert not M.one_sided_td({"market": "Passing TDs", "over_price": "+140", "under_price": ""})


def test_gate_uses_n3_markets_and_td_line(monkeypatch):
    seen = {}

    def fake_gate(rows, receipt, ko, now):
        seen["rows"] = rows
        return [(r, None, None, "g", ["MARKET_NOT_IN_N2"] + (["INVALID_OR_ONE_SIDED_ODDS"] if not r.get("under_price") else []))
                for r in rows]
    monkeypatch.setattr(M.E, "gate_rows", fake_gate)
    rows = [dict(market="Anytime TD", line="", over_price="+400", under_price=""),
            dict(market="Passing TDs", line="1.5", over_price="+140", under_price=""),
            dict(market="Receptions", line="4.5", over_price="-110", under_price="-110")]
    out = M.gate(rows, {}, {}, None)
    assert seen["rows"][0]["line"] == "0.5" and rows[0]["line"] == ""          # input not mutated
    assert out[0][4] == []                                                     # one-sided TD allowed
    assert out[1][4] == ["INVALID_OR_ONE_SIDED_ODDS"]                          # one-sided non-TD refused
    assert out[2][4] == ["MARKET_NOT_IN_N3"]                                   # N2 family stays with N2


def test_forward_refuses_capture_sha_mismatch(tmp_path):
    cap = tmp_path / "c.csv"; cap.write_text("player,market\n")
    rec = tmp_path / "r.json"; rec.write_text(json.dumps({"capture_file_sha256": "0" * 64}))
    a = argparse.Namespace(receipt=str(rec), capture=str(cap))
    with pytest.raises(SystemExit, match="CAPTURE_SHA256_MISMATCH"):
        M.forward(a)
