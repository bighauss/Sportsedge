"""Synthetic checks for bo1_primary_test.py (no provider data). PAPER / 0u."""
import json, sys
from pathlib import Path
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bo1_primary_test as T  # noqa: E402


def f(tmp, d, rows, status="FORWARD_SHADOW_PAPER_0U"):
    p = tmp / f"bo1_{d}.LOCAL_with_market.json"
    p.write_text(json.dumps(dict(status=status, slate_date_ct=d, rows=rows)))
    return p


def test_clear_win_passes_and_uncounted_is_skipped(tmp_path):
    good = [dict(p_bo1=0.8, p_raw=0.6, p_dk=0.6, y=1.0)] * 30 + [dict(p_bo1=0.3, p_raw=0.5, p_dk=0.5, y=0.0)] * 30
    a = f(tmp_path, "2026-12-19", good)
    b = f(tmp_path, "2026-12-20", [dict(p_bo1=0.1, p_raw=0.9, p_dk=0.9, y=1.0)], "EXPLORATORY_NOT_COUNTED_PAPER_0U")
    out = T.run([a, b], reps=500)
    assert out["verdict"] == "BEATS_BOTH_PAPER_ONLY_NOT_ADOPTED" and out["n_games"] == 60
    assert out["not_counted"] == [["2026-12-20", "EXPLORATORY_NOT_COUNTED_PAPER_0U"]]


def test_loses_to_dk_retires(tmp_path):
    rows = [dict(p_bo1=0.55, p_raw=0.5, p_dk=0.8, y=1.0)] * 20
    assert T.run([f(tmp_path, "2026-12-19", rows)], reps=200)["verdict"] == "LOSES_TO_DK_RETIRE_AS_MARKET_CHALLENGER"


def test_duplicate_and_out_of_window_dates_refused(tmp_path):
    r = [dict(p_bo1=0.5, p_raw=0.5, p_dk=0.5, y=1.0)]
    a = f(tmp_path, "2026-12-19", r)
    with pytest.raises(SystemExit):
        T.run([a, a], reps=10)
    with pytest.raises(SystemExit):
        T.run([f(tmp_path, "2027-01-02", r)], reps=10)
