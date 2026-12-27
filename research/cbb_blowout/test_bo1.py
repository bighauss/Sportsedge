"""Synthetic checks for CBB-BO1 (no live provider data)."""
import importlib.util, json, os, sys, tempfile
from pathlib import Path
import pytest

HERE = Path(__file__).resolve().parent
FDIR = os.environ.get("TORVIK_FORWARD_DIR", "")
_STUB = None
if not (Path(FDIR) / "forward.py").is_file():
    # The real module lives on another branch, so these tests never ran in CI. They use only its name join.
    _STUB = tempfile.TemporaryDirectory()
    FDIR = _STUB.name
    (Path(FDIR) / "forward.py").write_text("def norm(x):\n    return ''.join(c for c in x.lower() if c.isalnum())\n\nO = None\n")


def load():
    sys.argv = ["x", FDIR]
    spec = importlib.util.spec_from_file_location("bo1", HERE / "bo1_forward.py"); m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m); return m


def test_rule_only_nonconf_novdec_big():
    m = load()
    assert m.bo1_margin(20.0, 12, False) == pytest.approx(20.0 + m.DELTA)
    assert m.bo1_margin(-18.0, 11, False) == pytest.approx(-18.0 - m.DELTA)   # away favourite grows too
    assert m.bo1_margin(20.0, 12, True) == 20.0                                 # conference: unchanged
    assert m.bo1_margin(20.0, 1, False) == 20.0                                 # January: unchanged
    assert m.bo1_margin(14.9, 12, False) == 14.9                                # below cut


def test_blank_team_spread_is_home_line(tmp_path):
    m = load()
    p = tmp_path / "c.csv"
    p.write_text("player,team,game,market,line,over_price,under_price,capture_time_ct\n"
                 ",,Beta @ Alpha,Spread,-20.5,-110,-110,09:00 AM\n"
                 ",Beta,Gamma @ Beta,Spread,+3.5,-120,+100,09:00 AM\n")
    s = m.dk_spreads(p)
    assert s[(m.F.norm("Alpha"), m.F.norm("Beta"))]["h_line"] == -20.5
    g = s[(m.F.norm("Beta"), m.F.norm("Gamma"))]
    assert g["h_line"] == 3.5 and g["p_home"] > 0.5


def test_flipped_sign_capture_is_refused(tmp_path):
    m = load()
    p = tmp_path / "c.csv"
    p.write_text("player,team,game,market,line,over_price,under_price,capture_time_ct\n" + "".join(
        f",,Away{i} @ Home{i},Spread,+7.5,-110,-110,09:00 AM\n,,Away{i} @ Home{i},Moneyline,,-300,+240,09:00 AM\n"
        for i in range(6)))
    with pytest.raises(ValueError, match="SPREAD_SIGN_CONVENTION_MISMATCH"):
        m.dk_spreads(p)


def test_fit_file_matches_constant():
    m = load()
    fit = json.loads((HERE / "results" / "bo1_fit_train2022_25_hold2026.json").read_text())["fit"]
    assert fit["delta"] == m.DELTA and fit["n"] == 1132



def test_public_output_has_no_market_probabilities():
    src = (HERE / "bo1_forward.py").read_text()
    assert 'k != "p_dk"' in src and 'out.pop("_rows_local")' in src and "LOCAL_with_market" in src


def test_bo1_forward_is_invalidated_after_leak_audit():
    # 2026-12-26: DELTA was fit on current-rating Torvik columns; BO1 rows must never count.
    src = (HERE / "bo1_forward.py").read_text()
    assert 'status="INVALIDATED_TRAINING_LEAK_NOT_COUNTED_PAPER_0U"' in src
    assert '"FORWARD_SHADOW_PAPER_0U" if counted' not in src
