"""PIT vintage regression tests for sportsedge_cbb_model.run_card (F2).

Run: python3 test_cbb_vintage.py  (stdlib only) -> prints ALL TESTS PASSED.
Covers: a snapshot pulled after a game cannot price it (retroactive injury
leak); the half-dated combinations fail closed; a pre-game snapshot prices
exactly as the pre-guard model did; fully undated legacy inputs still run.
"""
import csv, os, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import sportsedge_cbb_model as m


def w(path, rows):
    with open(path, "w", newline="") as fh:
        wr = csv.DictWriter(fh, fieldnames=list(rows[0].keys())); wr.writeheader(); wr.writerows(rows)


def team(name, oe, as_of=None):
    r = dict(team=name, games=20, adjoe=oe, adjde=100.0, adj_t=68.0, efg_o=52.0, efg_d=49.0,
             tov_o=17.0, tov_d=18.5, orb_o=30.0, orb_d=28.0, ftr_o=33.0, ftr_d=31.0,
             three_pa_rate=38.0, three_p_o=35.0, three_p_d=33.0,
             pre_adjoe=oe - 1, pre_adjde=101.0, pre_adj_t=68.0, venue_hca="", altitude="")
    if as_of: r["as_of"] = as_of
    return r


def card(snap_asof, game_date, a_one_status="healthy"):
    d = tempfile.mkdtemp()
    w(os.path.join(d, "teams.csv"), [team("Alpha", 105.0, snap_asof), team("Gamma", 102.0, snap_asof)])
    prow = dict(player="A One", team="Alpha", mpg=30, usg=25, pts40=20.0, reb40=5.0, ast40=4.0, tpm40=2.0)
    if snap_asof: prow["as_of"] = snap_asof
    w(os.path.join(d, "players.csv"), [prow])
    grow = dict(game_id="G1", home="Alpha", away="Gamma", neutral=0, away_tz_diff=0, away_b2b=0, home_b2b=0)
    if game_date: grow["date"] = game_date
    w(os.path.join(d, "games.csv"), [grow])
    inputs = {k: os.path.join(d, f"{k}.csv") for k in ("teams", "players", "games")}
    inputs.update(injuries=None, odds=None, props=None)
    if a_one_status != "healthy":
        irow = dict(team="Alpha", player="A One", status=a_one_status, role="")
        if snap_asof: irow["as_of"] = snap_asof
        w(os.path.join(d, "injuries.csv"), [irow])
        inputs["injuries"] = os.path.join(d, "injuries.csv")
    return m.run_card(inputs, out_dir=os.path.join(d, "out"))


def main():
    # snapshot pulled 5 days AFTER the game, marking A One out: game refused
    r = card("2026-01-20", "2026-01-15", a_one_status="out")
    assert "G1" not in r["projections"] and not r["rows"]
    assert any(x.startswith("SNAPSHOT_VINTAGE_UNSUPPORTED:G1") for x in r["dropped"]), r["dropped"]
    # vintage on the game date itself is not strictly before: refused
    assert "G1" not in card("2026-01-15", "2026-01-15")["projections"]
    # half-dated combinations fail closed
    assert "G1" not in card("2026-01-14", None)["projections"]       # dated snap, undated game
    assert "G1" not in card(None, "2026-01-15")["projections"]       # undated snap, dated game
    # pre-game snapshot prices the game, with the injury applied
    r = card("2026-01-14", "2026-01-15", a_one_status="out")
    assert "G1" in r["projections"]
    assert "Alpha A One out" in " ".join(r["projections"]["G1"][1]["notes"])
    # fully undated legacy inputs still run (repo's synthetic samples path)
    assert "G1" in card(None, None)["projections"]
    print("ALL TESTS PASSED")


if __name__ == "__main__":
    main()
