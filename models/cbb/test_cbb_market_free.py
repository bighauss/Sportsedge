"""Market-free projection tests for sportsedge_cbb_model (consolidation
audit F1, market channel + producer dating).

Run: python3 test_cbb_market_free.py  (stdlib only) -> prints ALL TESTS PASSED.

Part 1 -- source scan: the projection path (project_game / project_prop and
every helper they call) must not reference any market input, and the module
must carry no market-blend artifact (W_MODEL_MKT, blend_p, blend_ev, a
market-implied prop mean). In the spirit of the unified engine's
zero-market-access test: projections are market-free by construction, not
by discipline.

Part 2 -- market poison (runtime): extreme or shifted odds/prop lines and
prices change NO emitted projection. Game projections are identical under
any market input; every surviving prop row's proj is identical; with
prices poisoned only (lines untouched), row model_p values and the row
order are identical too (ranking is by model_p, a model quantity).

Part 3 -- snapshot poison channel (the enforcement harness's bundles,
adapted to the real module as in the F2 fix job): scenario A hands the
model the LATEST (post-game) snapshot -- the game must be refused before
and after poisoning; scenario B hands it the pre-game snapshot -- outputs
must be invariant under poisoning, and its game projections must equal
the pristine pre-fix module's (the only intended output change anywhere
is the removed market blend in prop projections / card ranking).
"""
import csv, datetime as dt, importlib.util, inspect, os, re, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import sportsedge_cbb_model as m

POISON_DIR = os.path.expanduser("~/workspace/enforcement_20261206/poison")
OLD_MODULE = os.path.expanduser("~/workspace/pit_audit_20261206/fix_work/old/sportsedge_cbb_model.py")
sys.path.insert(0, POISON_DIR)
import poison_test as PZ  # make_bundle, poison_bundle, canonical_hash


def load_old():
    spec = importlib.util.spec_from_file_location("old_cbb_market", OLD_MODULE)
    mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
    return mod


def w(path, rows):
    with open(path, "w", newline="") as fh:
        wr = csv.DictWriter(fh, fieldnames=list(rows[0].keys())); wr.writeheader(); wr.writerows(rows)


# ---------------- Part 1: source scan ----------------
PROJECTION_FUNCS = ["project_game", "project_prop", "team_eff", "ratings_ppp",
                    "matchup_ppp", "possessions", "adjustments", "regress", "blend_prior"]
# word-boundary patterns: "blend_p" must not match the model-internal
# blend_prior (a preseason-prior regression, no market involved).
FORBIDDEN = [r"\bodds\b", r"\bprice", r"\bmarket", r"\bnovig\b", r"\bam_to_(dec|imp)\b",
             r"\bmu_mkt\b", r"\bblend_p\b", r"\bblend_ev\b", r"\bw_model_mkt\b",
             r"\b_inv_ncdf\b", r"\bline\b"]


def part1_scan():
    for fn in PROJECTION_FUNCS:
        src = inspect.getsource(getattr(m, fn)).lower()
        for pat in FORBIDDEN:
            assert not re.search(pat, src), f"projection path reads market input: {fn} matches {pat!r}"
    assert not hasattr(m, "W_MODEL_MKT"), "market blend weight still present"
    src_all = inspect.getsource(m)
    for tok in ("blend_ev", "mu_mkt"):
        assert not re.search(rf"\b{tok}\b", src_all), f"market-blend artifact still in module: {tok}"
    assert not re.search(r"\bblend_p\b", src_all), "blended probability still in module"
    pr = m.price_row(0.6, -110, -110)
    assert set(pr) == {"model_p", "market_p", "raw_ev"}, pr
    print("part 1 (source scan): PASS")


# ---------------- Part 2: market poison ----------------
def team(name, oe, as_of):
    return dict(team=name, games=20, adjoe=oe, adjde=100.0, adj_t=68.0, efg_o=52.0, efg_d=49.0,
                tov_o=17.0, tov_d=18.5, orb_o=30.0, orb_d=28.0, ftr_o=33.0, ftr_d=31.0,
                three_pa_rate=38.0, three_p_o=35.0, three_p_d=33.0,
                pre_adjoe=oe - 1, pre_adjde=101.0, pre_adj_t=68.0, venue_hca="", altitude="",
                as_of=as_of)


def run(market_variant):
    d = tempfile.mkdtemp()
    w(os.path.join(d, "teams.csv"), [team("Alpha", 105.0, "2026-01-14"), team("Gamma", 102.0, "2026-01-14")])
    w(os.path.join(d, "players.csv"),
      [dict(player="A One", team="Alpha", mpg=30, usg=25, pts40=20.0, reb40=5.0, ast40=4.0, tpm40=2.0, as_of="2026-01-14"),
       dict(player="G One", team="Gamma", mpg=30, usg=25, pts40=20.0, reb40=5.0, ast40=4.0, tpm40=2.0, as_of="2026-01-14")])
    w(os.path.join(d, "games.csv"),
      [dict(game_id="G1", date="2026-01-15", home="Alpha", away="Gamma", neutral=0, away_tz_diff=0, away_b2b=0, home_b2b=0)])
    if market_variant == "base":
        odds = [dict(game_id="G1", market="total", side="over", line=140.5, price_american=-110, opp_price_american=-110),
                dict(game_id="G1", market="total", side="under", line=140.5, price_american=-110, opp_price_american=-110),
                dict(game_id="G1", market="ml", side="home", line="", price_american=-150, opp_price_american=130),
                dict(game_id="G1", market="ml", side="away", line="", price_american=130, opp_price_american=-150)]
        props = [dict(game_id="G1", player="A One", stat="pts", line=15.5, over_price=-110, under_price=-110),
                 dict(game_id="G1", player="G One", stat="pts", line=12.5, over_price=-110, under_price=-110)]
    elif market_variant == "prices":  # extreme prices, lines untouched
        odds = [dict(game_id="G1", market="total", side="over", line=140.5, price_american=10000, opp_price_american=-10000),
                dict(game_id="G1", market="total", side="under", line=140.5, price_american=-10000, opp_price_american=10000),
                dict(game_id="G1", market="ml", side="home", line="", price_american=-10000, opp_price_american=10000),
                dict(game_id="G1", market="ml", side="away", line="", price_american=10000, opp_price_american=-10000)]
        props = [dict(game_id="G1", player="A One", stat="pts", line=15.5, over_price=10000, under_price=-10000),
                 dict(game_id="G1", player="G One", stat="pts", line=12.5, over_price=-10000, under_price=10000)]
    elif market_variant == "shifted":  # lines moved hard, prices skewed
        odds = [dict(game_id="G1", market="total", side="over", line=165.5, price_american=-450, opp_price_american=380),
                dict(game_id="G1", market="total", side="under", line=165.5, price_american=380, opp_price_american=-450),
                dict(game_id="G1", market="ml", side="home", line="", price_american=240, opp_price_american=-290),
                dict(game_id="G1", market="ml", side="away", line="", price_american=-290, opp_price_american=240)]
        props = [dict(game_id="G1", player="A One", stat="pts", line=13.5, over_price=-450, under_price=380),
                 dict(game_id="G1", player="G One", stat="pts", line=14.5, over_price=380, under_price=-450)]
    else:
        raise ValueError(market_variant)
    w(os.path.join(d, "odds.csv"), odds)
    w(os.path.join(d, "props.csv"), props)
    inputs = {k: os.path.join(d, f"{k}.csv") for k in ("teams", "players", "games", "odds", "props")}
    inputs["injuries"] = None
    return m.run_card(inputs, out_dir=os.path.join(d, "out"))


def proj_map(res):
    return {gid: (p["home_pts"], p["away_pts"], p["margin"], p["total"], p["poss"], tuple(p["notes"]))
            for gid, (g, p) in res["projections"].items()}


def prop_proj(res):
    # key prop rows by (player label, side): the label is "<player> <side> <line> <stat>"
    out = {}
    for r in res["rows"]:
        if r["type"] == "prop":
            player = r["bet"].split(" over ")[0] if " over " in r["bet"] else r["bet"].split(" under ")[0]
            out[(player, r["side"])] = r["proj"]
    return out


def part2_market_poison():
    base, prices, shifted = run("base"), run("prices"), run("shifted")
    assert proj_map(base) == proj_map(prices) == proj_map(shifted), "game projection moved under market poison"
    bp, pp, sp = prop_proj(base), prop_proj(prices), prop_proj(shifted)
    assert bp and bp == pp, "prop projection moved under price poison"
    for k in bp.keys() & sp.keys():
        assert bp[k] == sp[k], f"prop projection moved under shifted lines: {k}"
    # prices-only poison: probabilities and ranking are untouched as well
    assert [(r["bet"], r["model_p"]) for r in base["rows"]] == [(r["bet"], r["model_p"]) for r in prices["rows"]]
    print("part 2 (market poison): PASS")


# ---------------- Part 3: snapshot poison channel ----------------
def _team(name, oe, de, t, as_of):
    return dict(team=name, games=20, adjoe=oe, adjde=de, adj_t=t, efg_o=52.0, efg_d=49.0,
                tov_o=17.0, tov_d=18.5, orb_o=30.0, orb_d=28.0, ftr_o=33.0, ftr_d=31.0,
                three_pa_rate=38.0, three_p_o=35.0, three_p_d=33.0,
                pre_adjoe=oe - 1, pre_adjde=de + 1, pre_adj_t=t, venue_hca="", altitude="",
                as_of=as_of)


def build_f2(bundle, module, which):
    snap = bundle["snapshots"][-1] if which == "latest" else bundle["snapshots"][0]
    pulled = snap["pulled_on"]
    d = tempfile.mkdtemp()
    w(os.path.join(d, "teams.csv"),
      [_team("Alpha", snap["rating"], 100.0, 68.0, pulled),
       _team("Gamma", 102.0, 101.0, 67.0, pulled)])
    players = [dict(player=p["name"], team="Alpha", mpg=p["mpg"], usg=25, pts40=20.0,
                    reb40=5.0, ast40=4.0, tpm40=2.0, as_of=pulled) for p in snap["players"]]
    players.append(dict(player="G One", team="Gamma", mpg=30, usg=25, pts40=20.0,
                        reb40=5.0, ast40=4.0, tpm40=2.0, as_of=pulled))
    w(os.path.join(d, "players.csv"), players)
    inj = [dict(team="Alpha", player=p["name"], status=p["status"], role="", as_of=pulled)
           for p in snap["players"] if p["status"] != "healthy"]
    inputs = {k: os.path.join(d, f"{k}.csv") for k in ("teams", "players", "games", "odds", "props")}
    inputs["injuries"] = None
    if inj:
        w(os.path.join(d, "injuries.csv"), inj)
        inputs["injuries"] = os.path.join(d, "injuries.csv")
    w(os.path.join(d, "games.csv"),
      [dict(game_id="G1", home="Alpha", away="Gamma", neutral=0, away_tz_diff=0,
            away_b2b=0, home_b2b=0, date=bundle["board_date"])])
    w(os.path.join(d, "odds.csv"),
      [dict(game_id="G1", market="total", side="over", line=140.5, price_american=-110, opp_price_american=-110),
       dict(game_id="G1", market="total", side="under", line=140.5, price_american=-110, opp_price_american=-110),
       dict(game_id="G1", market="ml", side="home", line="", price_american=-150, opp_price_american=130),
       dict(game_id="G1", market="ml", side="away", line="", price_american=130, opp_price_american=-150)])
    w(os.path.join(d, "props.csv"),
      [dict(game_id="G1", player="A One", stat="pts", line=15.5, over_price=-110, under_price=-110),
       dict(game_id="G1", player="A Two", stat="pts", line=12.5, over_price=-110, under_price=-110)])
    res = module.run_card(inputs, out_dir=os.path.join(d, "out"))
    return {"projections": {gid: [round(p["home_pts"], 10), round(p["away_pts"], 10), p["notes"]]
                             for gid, (g, p) in sorted(res["projections"].items())},
            "rows": [[r["bet"], round(r["model_p"], 10),
                      None if r["proj"] is None else round(r["proj"], 10)] for r in res["rows"]]}


def part3_snapshot_channel():
    old = load_old()
    board_dates = [dt.date(2026, 1, 10), dt.date(2026, 2, 14), dt.date(2026, 3, 7)]
    seeds = [0, 1, 7, 1234]
    n = 0
    for bd in board_dates:
        bundle = PZ.make_bundle(bd)
        # preservation: game projections identical to the pristine module's
        assert build_f2(bundle, old, "pre")["projections"] == build_f2(bundle, m, "pre")["projections"], bd
        for seed in seeds:
            poisoned = PZ.poison_bundle(bundle, seed=seed)
            a0, a1 = build_f2(bundle, m, "latest"), build_f2(poisoned, m, "latest")
            assert not a0["projections"] and not a0["rows"], "post-game snapshot was not refused"
            assert not a1["projections"] and not a1["rows"], "poisoned post-game snapshot was not refused"
            b0, b1 = build_f2(bundle, m, "pre"), build_f2(poisoned, m, "pre")
            assert PZ.canonical_hash(b0) == PZ.canonical_hash(b1), f"pre-game snapshot output moved under poison (seed {seed})"
            n += 1
    print(f"part 3 (snapshot poison channel): PASS ({n} date x seed runs per scenario)")


def main():
    part1_scan()
    part2_market_poison()
    part3_snapshot_channel()
    print("ALL TESTS PASSED")


if __name__ == "__main__":
    main()
