import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import edge_dashboard as E


def test_wilson_bounds_and_empty():
    assert E.wilson(0, 0) is None
    lo, hi = E.wilson(5, 10)
    assert lo < 0.5 < hi and 0 <= lo and hi <= 1


def test_ece_perfect_and_miscalibrated():
    assert E.ece([(0.1, 0.0), (0.9, 1.0)]) == 0.1
    assert E.ece([(0.9, 0.0), (0.9, 0.0)]) == 0.9
    assert E.ece([]) is None


def test_capture_date_from_filename():
    assert E.capture_date("cbb_lines_20261202_close.csv") == "2026-12-02"


def test_reported_rows_carry_comment_ids():
    for row in E.REPORTED:
        assert len(row) == 7 and (row[6] == "-" or row[6].isdigit())
