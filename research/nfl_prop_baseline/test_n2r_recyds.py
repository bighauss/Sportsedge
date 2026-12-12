"""Tests for the N2-R shadow challenger (synthetic data; no live provider data)."""
import json, random, sys
from pathlib import Path
import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import n2r_recyds as M  # noqa: E402
import p1_reconstructed as R  # noqa: E402


class FakeQ:
    MIN_BIN = 5
    @staticmethod
    def fit_table(by_stat, edges=None, train_seasons=None):
        out = {"edges_by_stat": {}, "stats": {}}
        for st, rows in by_stat.items():
            e = edges or (0, 10, 25, 50, 100, 200, 1e9)
            out["edges_by_stat"][st] = list(e)
            st_bins = {}
            for i in range(len(e) - 1):
                n = sum(1 for f, y in rows if e[i] <= f < e[i + 1])
                if n >= FakeQ.MIN_BIN:
                    st_bins[str(i)] = {"n": n}
            out["stats"][st] = st_bins
        return out


def pairs(low=True):
    rnd = random.Random(1)
    fs = [0.5, 1, 2, 3, 4, 6, 8, 9, 12, 13, 20, 30, 60] if low else [30, 60]
    return {s: [(f, rnd.random() * 20) for f in fs for _ in range(6)] for s in ("receiving_yards", "receptions", "rushing_yards")}


def test_only_receiving_yards_changes_and_hook_restored(monkeypatch):
    monkeypatch.setattr(M, "_frozen_table_b", lambda Q, p, base: json.loads(json.dumps(base)))
    p = pairs(); base = FakeQ.fit_table(p)
    t = M.table_n2r(FakeQ, p, base)
    for st in ("receptions", "rushing_yards"):
        assert t["stats"][st] == base["stats"][st] and t["edges_by_stat"][st] == base["edges_by_stat"][st]
    assert t["edges_by_stat"]["receiving_yards"] == list(M.REC_YDS_EDGES)
    assert base["edges_by_stat"]["receiving_yards"] != list(M.REC_YDS_EDGES)   # base not mutated
    assert M.RB.table_b.__name__ == "table_b" and M.RB.table_b.__module__ == "p1r_b"   # frozen hook untouched


def test_missing_low_bin_stops(monkeypatch):
    monkeypatch.setattr(M, "_frozen_table_b", lambda Q, p, base: json.loads(json.dumps(base)))
    p = pairs(low=False)
    with pytest.raises(SystemExit, match="PREREG_STOP"):
        M.table_n2r(FakeQ, p, FakeQ.fit_table(p))


def test_edges_frozen():
    assert M.REC_YDS_EDGES == (0, 2.5, 5, 7.5, 10, 15, 25, 50, 100, 200, 1e9)
    assert list(R.TRAIN) == [2018, 2019, 2020, 2021, 2022]


def test_capture_hash_mismatch_refuses(tmp_path):
    cap = tmp_path / "c.csv"; cap.write_text("x\n")
    rc = tmp_path / "r.json"; rc.write_text(json.dumps({"capture_file_sha256": "0" * 64, "capture_date": "2026-12-13"}))
    a = type("A", (), dict(receipt=str(rc), capture=str(cap)))()
    with pytest.raises(SystemExit, match="CAPTURE_SHA256_MISMATCH"):
        M.forward(a)
