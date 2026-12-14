"""End-to-end test on synthetic sample inputs. Run: python3 test_sportsedge_nba_model.py"""
import os, csv, tempfile
import sportsedge_nba_model as m

HERE = os.path.dirname(os.path.abspath(__file__))
NAMES = ["teams", "games", "injuries", "players", "positional_defense", "odds", "props"]


def _write_samples():
    # sample/ is gitignored (models/*/sample/): build the synthetic inputs here so a fresh
    # checkout (CI full-suite) does not read an empty slate. Load by path: models/cfb and
    # models/mlb also have a make_samples module.
    import importlib.util
    spec = importlib.util.spec_from_file_location("nba_make_samples", os.path.join(HERE, "make_samples.py"))
    mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod); mod.main()

def test_all():
    # pricing sanity
    assert abs(m.am_to_dec(-110) - 1.9091) < 1e-3 and m.am_to_dec(150) == 2.5
    po, push = m.p_over(220, 18, 220.0)
    assert 0 < push < 0.05 and abs(po - (1 - po - push)) < 1e-9
    assert m.stars(0.07) == 5 and m.stars(0.001) == 1
    _write_samples()
    out = tempfile.mkdtemp()
    res = m.run_card({n: os.path.join(HERE, "sample", n + ".csv") for n in NAMES}, out)
    pr = res["projections"]
    g1 = pr["G1"]
    assert 200 < g1["total"] < 260 and abs(g1["home_pts"] + g1["away_pts"] - g1["total"]) < 1e-6
    assert "B2B" in g1["inputs"] and "altitude" in g1["inputs"] and "Aaron Gordon" in g1["inputs"]
    picks = res["picks"]
    assert picks, "expected some +EV picks"
    evs = [p["blend_ev"] for p in picks]
    assert evs == sorted(evs, reverse=True) and all(e > 0 for e in evs)
    for p in picks:
        if p["ou"] == "UNDER": assert p["line"] >= p["projection"]
        if p["ou"] == "OVER": assert p["line"] <= p["projection"]
        assert 1 <= p["stars"] <= 5
    rows = list(csv.DictReader(open(res["csv"])))
    assert len(rows) == len(picks)
    assert "SportsEdge NBA RUN IT card" in open(res["md"]).read()
    # minutes redistribution: Watson gains Gordon's minutes
    players = m.project_players(m.load_inputs({n: os.path.join(HERE, "sample", n + ".csv") for n in NAMES}), pr)
    assert players["Peyton Watson"]["min"] > 20 and players["Aaron Gordon"]["min"] == 0
    print(open(res["md"]).read())
    print(f"OK: {len(picks)} picks; markets: {sorted({p['market'] for p in picks})}")

def test_period_ml_tie_is_push():
    proj = {"margin": 2.0, "total": 226.0, "home": "H", "away": "A", "home_pts": 114.0, "away_pts": 112.0}
    for seg in ("1H", "1Q"):
        ph, uh, _, _ = m.price_game_market({"market": f"{seg}_ML", "selection": "H", "line": ""}, proj)
        pa, ua, _, _ = m.price_game_market({"market": f"{seg}_ML", "selection": "A", "line": ""}, proj)
        assert uh > 0.02 and abs(uh - ua) < 1e-12, (seg, uh, ua)
        assert abs(ph + pa + uh - 1) < 1e-9, (seg, ph, pa, uh)
    fp, fu, _, _ = m.price_game_market({"market": "ML", "selection": "H", "line": ""}, proj)
    fa, _, _, _ = m.price_game_market({"market": "ML", "selection": "A", "line": ""}, proj)
    assert fu == 0.0 and abs(fp + fa - 1) < 1e-9


if __name__ == "__main__":
    test_all()
    test_period_ml_tie_is_push()
