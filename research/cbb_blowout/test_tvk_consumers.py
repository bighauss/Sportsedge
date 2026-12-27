"""Every Torvik super_sked consumer reads the frozen pre-game list, not current-rating cols 13/19/20, and keeps
A/B finals in order (synthetic 55-column rows; no real Torvik bytes)."""
import csv, importlib.util, io, json, subprocess, sys, types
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


def csvbytes(rows):
    f = io.StringIO(); csv.writer(f).writerows(rows); return f.getvalue().encode()


def mod(rel, name):
    spec = importlib.util.spec_from_file_location(name, R / rel)
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m


def test_fit_1h_loader(tmp_path):
    m = mod("cbb_first_half/fit_1h.py", "fit_1h_t")
    m.F = types.SimpleNamespace(norm=str.lower)
    T = m.torvik(csvbytes([row(), row("G2", pre="")]))
    assert list(T.values()) == [(70.0, 86.2)]
    with pytest.raises(LayoutError):
        m.torvik(csvbytes([row(ncol=NCOL - 1)]))


def test_fit_2h_loader(tmp_path):
    m = mod("cbb_second_half/fit_2h.py", "fit_2h_t")
    T = m.torvik(csvbytes([row(), row("G2", pre="")]))
    assert dict(T) == {(m.date(2026, 1, 6), 82.0, 72.0): [(70.0, 86.2)]}
    with pytest.raises(LayoutError):
        m.torvik(csvbytes([row(pre=PRE.format(g="OTHER"))]))


def test_fit_bo1_loader(tmp_path):
    m = mod("cbb_blowout/fit_bo1.py", "fit_bo1_t")
    (g,) = m.load(csvbytes([row(), row("G2", pre="")]))
    assert (g["pm"], g["pt"], g["ym"], g["yt"]) == (pytest.approx(-16.2), pytest.approx(156.2), 10.0, 154.0)
    with pytest.raises(LayoutError):
        m.load(csvbytes([row(ncol=NCOL - 1)]))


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


# ---- Dot review 8108299294 (synthetic in-memory/tmp inputs only; no real Torvik/ESPN bytes) -----------------
FITS = [("cbb_first_half/fit_1h.py", "fit_1h_d"), ("cbb_second_half/fit_2h.py", "fit_2h_d")]
PRE2 = "['G1', '1/6/26', 'x', 75.0, 80.0, 82.0, 72.0, 0, 0, 68.4]"      # second projection version of G1


def fitmod(rel, name):
    m = mod(rel, name)
    m.F = types.SimpleNamespace(norm=str.lower)
    return m


def event(eid="401", home="HomeU", away="AwayU", h=(40.0, 32.0), a=(30.0, 52.0), state="post"):
    side = lambda team, ls, ha: dict(homeAway=ha, score=str(sum(ls)), linescores=[dict(value=x) for x in ls],
                                     team=dict(location=team, shortDisplayName=team, displayName=team))
    return dict(id=eid, date="2026-01-07T01:00Z", competitions=[dict(status=dict(type=dict(state=state, completed=True)),
                competitors=[side(home, h, "home"), side(away, a, "away")])])


def sbfile(tmp_path, name, events):
    (tmp_path / name).write_text(json.dumps(dict(events=events)))


def one_join(m, rows, sbs):
    return m.join(m.torvik(csvbytes(rows)), m.halves(sbs))


def sbbytes(*events):
    return json.dumps(dict(events=list(events))).encode()


@pytest.mark.parametrize("rel,name", FITS)
def test_claim2_conflicting_projection_versions_held_either_order(rel, name):
    m = fitmod(rel, name)
    sbs = [("sb_20260107.json", sbbytes(event()))]
    for rows in ([row(), row(pre=PRE2)], [row(pre=PRE2), row()]):
        joined, miss = one_join(m, rows, sbs)
        assert (joined, miss) == ([], 1)                     # HOLD, never "last row wins"


@pytest.mark.parametrize("rel,name", FITS)
def test_claim2_exact_duplicate_rows_idempotent(rel, name):
    m = fitmod(rel, name)
    sbs = [("sb_20260107.json", sbbytes(event()))]
    once, twice = one_join(m, [row()], sbs), one_join(m, [row(), row()], sbs)
    assert once == twice and len(once[0]) == 1 and once[1] == 0
    assert (once[0][0]["ph"], once[0][0]["pa"]) == (86.2, 70.0)   # Torvik A = AwayU


def test_claim2_fit_2h_held_identity_does_not_fall_through_to_same_score_game():
    # G1 has two conflicting versions; G9 (other teams, same date and final) must not absorb G1's ESPN event
    m = fitmod("cbb_second_half/fit_2h.py", "fit_2h_e")
    g9 = row("G9", pre="['G9', '1/6/26', 'x', 60.0, 61.0, 82.0, 72.0, 0, 0, 68.4]"); g9[8], g9[14] = "X", "Y"
    T = m.torvik(csvbytes([row(), row(pre=PRE2), g9]))
    joined, miss = m.join(T, m.halves([("sb_20260107.json", sbbytes(event()))]))
    assert (joined, miss) == ([], 1)


@pytest.mark.parametrize("rel,name", FITS)
def test_claim3_pins_bind_the_bytes_actually_parsed(tmp_path, rel, name):
    m = fitmod(rel, name)
    sked = csvfile(tmp_path, [row()]); sbdir = tmp_path / "sb"; sbdir.mkdir()
    sbfile(sbdir, "sb_20260107.json", [event()])
    orig_sked, orig_sb = Path(sked).read_bytes(), (sbdir / "sb_20260107.json").read_bytes()
    sk, sbs = m.read_inputs(sked, str(sbdir))
    Path(sked).write_bytes(csvbytes([row(pre=PRE2)]))                       # replaced after the single read
    sbfile(sbdir, "sb_20260107.json", [event(h=(41.0, 32.0))]); sbfile(sbdir, "sb_20260110.json", [event("402")])
    pins = m.input_pins(sk, sbs)
    import hashlib
    h = lambda b: hashlib.sha256(b).hexdigest()
    assert pins["super_sked_sha256"] == h(orig_sked) and pins["scoreboards_n"] == 1
    assert pins["scoreboards_manifest_sha256"] == h(f"{h(orig_sb)}  sb_20260107.json\n".encode())
    joined, _ = m.join(m.torvik(sk), m.halves(sbs))
    assert (joined[0]["pa"], joined[0]["ph"]) == (70.0, 86.2) and joined[0]["h1h"] == 40.0   # parsed = pinned


def test_claim3_fit_bo1_hashes_the_bytes_it_loads(tmp_path):
    m = mod("cbb_blowout/fit_bo1.py", "fit_bo1_d")
    p = csvfile(tmp_path, [row()], "super_2026.csv")
    raw = m.read_seasons([p])
    Path(p).write_bytes(csvbytes([row(pre=PRE2)]))
    import hashlib
    assert hashlib.sha256(raw[2026]).hexdigest() != hashlib.sha256(Path(p).read_bytes()).hexdigest()
    (g,) = m.load(raw[2026])
    assert g["pm"] == pytest.approx(-16.2)


@pytest.mark.parametrize("rel,name", FITS)
def test_claim4_same_event_in_two_files_joins_once_with_id(rel, name):
    m = fitmod(rel, name)
    sbs = [("sb_20260106.json", sbbytes(event())), ("sb_20260107.json", sbbytes(event()))]
    joined, miss = one_join(m, [row()], sbs)
    assert len(joined) == 1 and miss == 0 and joined[0]["id"] == "401"


@pytest.mark.parametrize("rel,name", FITS)
@pytest.mark.parametrize("other", [dict(h=(41.0, 32.0)), dict(state="in"), dict(home="OtherU")])
def test_claim4_mismatched_duplicate_event_refused(rel, name, other):
    m = fitmod(rel, name)
    for sbs in ([("a_sb.json", sbbytes(event())), ("b_sb.json", sbbytes(event(**other)))],
                [("a_sb.json", sbbytes(event(**other))), ("b_sb.json", sbbytes(event()))]):
        with pytest.raises(ValueError, match="SCOREBOARD_EVENT_CONFLICT"):
            list(m.halves(sbs))


@pytest.mark.parametrize("rel,name", [("cbb_blowout/fit_bo1.py", "fit_bo1_e")])
def test_claim1_2_bo1_duplicates_and_conflicting_finals(rel, name):
    m = mod(rel, name)
    assert len(m.load(csvbytes([row(), row()]))) == 1                        # exact duplicate idempotent
    assert m.load(csvbytes([row(), row(pre=PRE2)])) == m.load(csvbytes([row(pre=PRE2), row()])) == []
    bad = row(); bad[28] = "71.0"                                             # list 82-72 vs cols 82-71: held
    assert m.load(csvbytes([bad, row("G2", pre=PRE.format(g="G2"))])) != [] and len(m.load(csvbytes([bad]))) == 0


def test_claim1_consumer_short_list_raises_layout_error():
    m = mod("cbb_blowout/fit_bo1.py", "fit_bo1_f")
    with pytest.raises(LayoutError, match="PREGAME_LIST"):
        m.load(csvbytes([row(pre="['G1', '1/6/26', 'x', 70.0, 86.2]")]))


def test_torvik_residuals_duplicates_idempotent_conflicts_held(tmp_path):
    script = str(R / "audits/score_dispersion_20261212/cbb_torvik_residuals.py")
    run = lambda rows: subprocess.run([sys.executable, "-I", script, csvfile(tmp_path, rows, "d.csv")],
                                      capture_output=True, text=True).stdout
    assert "D1 games with projection+final: 2" in run([row(), row(), row("G2"), row("G3", pre="")])
    assert "D1 games with projection+final: 1" in run([row(), row(pre=PRE2), row("G2")])


def test_claim2_fit_2h_versions_with_different_finals_held():
    # old code: the 82-72 version joined alone (score key unique) although its source game has two versions
    m = fitmod("cbb_second_half/fit_2h.py", "fit_2h_g")
    other = "['G1', '1/6/26', 'x', 75.0, 80.0, 80.0, 70.0, 0, 0, 68.4]"
    r2 = row(pre=other); r2[27], r2[28] = "80.0", "70.0"
    for rows in ([row(), r2], [r2, row()]):
        assert one_join(m, rows, [("sb_20260107.json", sbbytes(event()))]) == ([], 1)
