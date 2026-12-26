"""Every Torvik super_sked consumer reads the frozen pre-game list, not current-rating cols 13/19/20, and keeps
A/B finals in order (synthetic 55-column rows; no real Torvik bytes)."""
import csv, importlib.util, subprocess, sys, types
from pathlib import Path
import pytest
from tvk_pregame import NCOL, LayoutError

R = Path(__file__).resolve().parents[1]
PRE = "['{g}', '1/6/26', 'x', 70.0, 86.2, 82.0, 72.0, 0, 0, 68.4]"   # B favoured by 16.2; A won 82-72


def row(gid="G1", date="1/6/26", pre=None, ncol=NCOL):
    r = [""] * NCOL
    r[0], r[1], r[2], r[8], r[14] = gid, date, "SEC at ACC", "AwayU", "HomeU"
    r[13], r[19], r[20] = "71.9", "60.0", "68.0"                   # current-rating/tempo columns: never read
    r[27], r[28], r[29], r[30] = "82.0", "72.0", "AwayU", "HomeU"    # col 27 = A final, 29 = winner
    r[50] = "['1/6/26', 200.0]"
    r[-1] = PRE.format(g=gid) if pre is None else pre
    return r[:ncol]


def csvfile(tmp_path, rows, name="2026_super_sked.csv"):
    p = tmp_path / name
    with open(p, "w", newline="") as f:
        csv.writer(f).writerows(rows)
    return str(p)


def mod(rel, name):
    spec = importlib.util.spec_from_file_location(name, R / rel)
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m


def test_fit_1h_loader(tmp_path):
    m = mod("cbb_first_half/fit_1h.py", "fit_1h_t")
    m.F = types.SimpleNamespace(norm=str.lower)
    T = m.torvik(csvfile(tmp_path, [row(), row("G2", pre="")]))
    assert list(T.values()) == [(70.0, 86.2)]
    with pytest.raises(LayoutError):
        m.torvik(csvfile(tmp_path, [row(ncol=NCOL - 1)]))


def test_fit_2h_loader(tmp_path):
    m = mod("cbb_second_half/fit_2h.py", "fit_2h_t")
    T = m.torvik(csvfile(tmp_path, [row(), row("G2", pre="")]))
    assert dict(T) == {(m.date(2026, 1, 6), 82.0, 72.0): [(70.0, 86.2)]}
    with pytest.raises(LayoutError):
        m.torvik(csvfile(tmp_path, [row(pre=PRE.format(g="OTHER"))]))


def test_fit_bo1_loader(tmp_path):
    m = mod("cbb_blowout/fit_bo1.py", "fit_bo1_t")
    (g,) = m.load(csvfile(tmp_path, [row(), row("G2", pre="")]))
    assert (g["pm"], g["pt"], g["ym"], g["yt"]) == (pytest.approx(-16.2), pytest.approx(156.2), 10.0, 154.0)
    with pytest.raises(LayoutError):
        m.load(csvfile(tmp_path, [row(ncol=NCOL - 1)]))


def test_torvik_residuals_script(tmp_path):
    p = csvfile(tmp_path, [row(), row("G2"), row("G3", pre="")])
    out = subprocess.run([sys.executable, "-I", str(R / "audits/score_dispersion_20261212/cbb_torvik_residuals.py"), p],
                         capture_output=True, text=True)
    assert "D1 games with projection+final: 2" in out.stdout
    # total residual (82+72) - (70+86.2) = -2.2: pre-game list, not cols 20/19 (154 - 128 = +26)
    assert "mean total residual (all) -2.20" in out.stdout
    bad = subprocess.run([sys.executable, "-I", str(R / "audits/score_dispersion_20261212/cbb_torvik_residuals.py"),
                          csvfile(tmp_path, [row(ncol=NCOL - 1)], "bad.csv")], capture_output=True, text=True)
    assert bad.returncode != 0 and "SUPER_SKED_LAYOUT_CHANGED" in bad.stderr
