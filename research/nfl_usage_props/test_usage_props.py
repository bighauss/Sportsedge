"""Synthetic-fixture tests for U1 (no real data, no prices)."""
import copy
import csv
import io
import json
import math
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import cli as C  # noqa: E402
import fit_eval as F  # noqa: E402
import usage_props as U  # noqa: E402

P = copy.deepcopy(U.DEFAULT)


def row(pid, season, week, team="AAA", pos="WR", name=None, **st):
    d = {"pid": pid, "name": name or pid, "pos": pos, "team": team, "season": season, "week": week,
         "stype": "REG", "game_id": f"{season}_{week:02d}_{team}"}
    for s in U.STATS:
        d[s] = float(st.get(s, 0))
    return d


def league(weeks=6, season=2024):
    rows = []
    for w in range(1, weeks + 1):
        rows += [row("qb", season, w, pos="QB", att=35, cmp=22, pyd=250, ptd=2, car=3, ryd=10),
                 row("wr", season, w, tgt=10, rec=7, ycd=90, ctd=1 if w % 2 else 0),
                 row("rb", season, w, pos="RB", car=20, ryd=85, rtd=1, tgt=3, rec=2, ycd=15),
                 row("te", season, w, pos="TE", tgt=5, rec=3, ycd=30)]
    return U.attach(rows, {(r["game_id"], "rb"): (4, 0) for r in rows}, {(r["game_id"], "AAA"): (5, 4) for r in rows})


def test_cameo_attempt_share_does_not_price_a_pass_prop():
    """A backup's prior share must not be sold as a starter attempt line."""
    rows = []
    for w in range(1, 7):
        rows += [row("qb1", 2024, w, pos="QB", name="Starter", att=34, cmp=22, pyd=240, ptd=1),
                 row("qb2", 2024, w, pos="QB", name="New Guy", att=1, cmp=1, pyd=8)]
    e = U.Engine(P)
    for wk in U.by_week(U.attach(rows)):
        e.update(wk)
    cameo = C.price_rows(e, [{"player": "New Guy", "team": "AAA", "market": "pass attempts", "line": "28.5"}], P)
    assert cameo[0]["status"] == "BLOCKED_QB_ATTEMPT_SHARE"
    assert "p_over" not in cameo[0] and "u1_mean" not in cameo[0]
    starter = C.price_rows(e, [{"player": "Starter", "team": "AAA", "market": "pass attempts", "line": "28.5"}], P)
    assert starter[0]["status"] == "PROJECTED"
    assert float(starter[0]["u1_mean"]) >= U.MIN_PASS_ATTEMPTS
    # The block is passing-only. A rush line on the same player still follows the old path.
    rush = C.price_rows(e, [{"player": "New Guy", "team": "AAA", "market": "rush attempts", "line": "2.5"}], P)
    assert rush[0]["status"] == "PROJECTED"


def test_shares_and_team_volume_from_prior_weeks_only():
    e = U.Engine(P)
    for wk in U.by_week(league()):
        e.update(wk)
    m, f = e.project("wr")
    assert f["tgt_share"] == pytest.approx(10 / 35)          # targets / team pass attempts
    assert f["team_pass_att"] < 35 + 1e-9 and f["team_pass_att"] > 34   # shrunk toward team prior 34
    assert m["tgt"] == pytest.approx(f["tgt_share"] * f["team_pass_att"])
    assert f["rz_carry_share"] == 0 and e.project("rb")[1]["rz_carry_share"] == pytest.approx(4 / 5)


def test_hindsight_target_week_and_later_rows_cannot_move_projection():
    rows = league(8)
    base = C.engine_before(rows, 2024, 6, P).project("wr")
    tampered = copy.deepcopy(rows)
    for r in tampered:
        if r["week"] >= 6:
            r["tgt"], r["ycd"], r["t_att"] = 99, 999, 120
    assert C.engine_before(tampered, 2024, 6, P).project("wr") == base


def test_time_order_and_duplicate_week_rejected():
    e = U.Engine(P)
    wk = U.by_week(league(2))
    e.update(wk[1])
    with pytest.raises(ValueError):
        e.update(wk[0])
    with pytest.raises(ValueError):
        e.update(wk[1])
    with pytest.raises(ValueError):
        U.Engine(P).update(wk[0] + wk[1])     # mixed weeks in one fold


def test_decay_weights_recent_games_more():
    rows = [row("wr", 2024, w, tgt=2 if w < 4 else 12, ycd=10) for w in range(1, 7)]
    rows = U.attach(rows + [row("qb", 2024, w, pos="QB", att=30) for w in range(1, 7)])
    fast, slow = dict(P, lam_player=0.5), dict(P, lam_player=1.0)
    ef, es = U.Engine(fast), U.Engine(slow)
    for wk in U.by_week(rows):
        ef.update(wk); es.update(wk)
    assert ef.project("wr")[1]["tgt_share"] > es.project("wr")[1]["tgt_share"]


def test_unknown_player_has_no_projection():
    assert U.Engine(P).project("ghost") is None


def test_nb_and_poisson_sum_to_one_and_moments():
    for r in (2.0, 1e6):
        ps = [U.nb_pmf(y, 4.0, r) for y in range(200)]
        assert sum(ps) == pytest.approx(1, abs=1e-9)
        assert sum(y * p for y, p in enumerate(ps)) == pytest.approx(4.0, abs=1e-6)
    var = sum((y - 4) ** 2 * U.nb_pmf(y, 4.0, 2.0) for y in range(400))
    assert var == pytest.approx(4 + 16 / 2, rel=1e-6)


def test_gammainc_matches_exponential_and_yard_cdf_mean():
    assert U.gammainc(1.0, 2.0) == pytest.approx(1 - math.exp(-2))
    assert U.gammainc(3.0, 50.0) == pytest.approx(1.0, abs=1e-12)
    mu, ab, k = 60.0, [-4.0, 2.0], 2.0
    p0 = U.p_zero(mu, ab)
    assert U.yard_cdf(0, mu, ab, k) == pytest.approx(p0)
    # E[Y] = integral of survival function
    ey = sum(1 - U.yard_cdf(y + 0.5, mu, ab, k) for y in range(0, 2000))
    assert ey == pytest.approx(mu, rel=0.02)


def test_prob_over_markets_and_pushes():
    m = {"att": 30, "cmp": 20, "pyd": 220, "ptd": 1.5, "int": .7, "car": 10, "ryd": 45, "rtd": .3,
         "tgt": 6, "rec": 4, "ycd": 50, "ctd": .3}
    po, pp = U.prob_over("receptions", m, 4, P)
    assert pp > 0 and po + pp < 1
    assert U.prob_over("receptions", m, 3.5, P)[1] == 0
    any_td = U.prob_over("anytime_td", m, 0.5, P)[0]
    assert any_td == pytest.approx(1 - math.exp(-0.6), abs=1e-6)    # Poisson default, rtd+ctd
    assert U.prob_over("td_2plus", m, 0.5, P)[0] < any_td           # 2+ clamps line to 1.5
    lo, hi = U.prob_over("rush_rec_yds", m, 80.5, P)[0], U.prob_over("rush_rec_yds", m, 120.5, P)[0]
    assert 0 < hi < lo < 1                                         # alternate rungs monotone
    with pytest.raises(KeyError):
        U.prob_over("longest_rush", m, 15.5, P)


def test_market_aliases_cover_p2s_capture_names():
    for n in ("Pass Yds", "Rec Yds", "Rush Yds", "Receptions", "Pass TDs", "Rush+Rec Yds",
              "Pass Attempts", "Pass Completions", "Anytime TD"):
        assert U.market_of(n) in U.MARKETS
    assert U.market_of("Longest Reception") in U.NO_MODEL
    assert U.market_of("Kicking Points") is None


def test_cli_prices_lines_and_labels_failures(tmp_path):
    rows = league(6)
    rows += U.attach([row("x1", 2024, 1, team="BBB", name="Dup Name"), row("x2", 2024, 1, team="BBB", name="Dup Name")])
    e = C.engine_before(rows, 2024, 7, P)
    lines = [{"player": n, "team": t, "market": mk, "line": ln, "over_price": "-110", "book": "DK"}
             for n, t, mk, ln in [("wr", "AAA", "Receptions", "6.5"), ("wr", "AAA", "Longest Reception", "20.5"),
                                  ("zz", "AAA", "Receptions", "3.5"), ("Dup Name", "BBB", "Receptions", "1.5"),
                                  ("wr", "AAA", "Kicking Points", "5.5"), ("wr", "AAA", "Receptions", "x")]]
    out = C.price_rows(e, lines, P)
    st = [r["status"] for r in out]
    assert st[0] == "PROJECTED" and 0 < out[0]["p_over"] < 1 and out[0]["over_price"] == "-110"
    assert st[1].startswith("NO_MODEL") and st[2] == "NO_PLAYER" and st[3] == "AMBIGUOUS_PLAYER"
    assert st[4].startswith("NO_MODEL") and st[5] == "BAD_LINE"
    p = tmp_path / "o.csv"
    C.write_csv(p, out)
    assert len(list(csv.DictReader(open(p)))) == len(lines) and (p.stat().st_mode & 0o077) == 0


def test_name_and_team_normalization():
    assert C.norm("Amon-Ra St. Brown") == C.norm("amon ra st brown")
    assert C.norm("Marvin Harrison Jr.") == "marvin harrison"
    assert C.team_code("LAR") == "LA" and C.team_code("wsh") == "WAS"


def test_warehouse_freeze_fails_closed_and_reads_only_before_freeze(tmp_path):
    sys.path.insert(0, str(HERE.parent / "nfl_warehouse"))
    import warehouse as WH
    hdr = "player_id,player_display_name,position,team,season,week,season_type,game_id," + ",".join(U.SRC.values())
    raw = (hdr + "\nP1,A B,WR,AAA,2024,1,REG,G1," + ",".join(["1"] * len(U.SRC)) + "\n").encode()
    WH.capture("stats_player_week_2024", raw, "2026-12-13T02:00:00Z", "https://example.invalid/s.csv", tmp_path)
    with pytest.raises(U.NoData):
        U.load_warehouse(tmp_path, "2026-12-13T02:00:00Z", [2024], pbp=False)   # not strictly before
    rows = U.load_warehouse(tmp_path, "2026-12-13T02:00:01Z", [2024], pbp=False)
    assert len(rows) == 1 and rows[0]["tgt"] == 1 and rows[0]["t_att"] == 1


def test_pbp_red_zone_parser():
    hdr = "game_id,posteam,yardline_100,rush_attempt,pass_attempt,rusher_player_id,receiver_player_id"
    body = ["G,AAA,10,1,0,R1,NA", "G,AAA,30,1,0,R1,NA", "G,AAA,5,0,1,NA,W1", "G,AAA,NA,1,0,R1,NA",
            "G,AAA,15,0,1,NA,NA"]
    p, t = U.parse_pbp_rz(("\n".join([hdr] + body) + "\n").encode())
    assert p[("G", "R1")] == [1, 0] and p[("G", "W1")] == [0, 1] and t[("G", "AAA")] == [1, 1]


def test_fit_recovers_dispersion_and_td_coefficients_on_synthetic_data():
    import random
    rnd = random.Random(7)
    recs = []
    for _ in range(3000):
        a, c = rnd.uniform(0.2, 3), rnd.uniform(2, 20)
        mu = 0.15 * a + 0.01 * c
        y = sum(1 for _ in range(50) if rnd.random() < mu / 50)
        recs.append({"f": {"rz_car_exp": a}, "m": {"car": c}, "y": {"rtd": y}})
    b = F.fit_td(recs, "rz_car_exp", "car", "rtd")
    assert b[0] == pytest.approx(0.15, abs=0.04) and b[1] == pytest.approx(0.01, abs=0.006)
    data = [(x, z) for x in (-1.0, 1.0) for z in (0.0, 1.0)] * 25
    assert F.logistic(data) == pytest.approx([0.0, 0.0], abs=1e-6)
    # P(zero)=0.2 at x=0, 0.5 at x=1  ->  a = ln 4, b = -ln 4
    data = [(0.0, 1.0)] * 20 + [(0.0, 0.0)] * 80 + [(1.0, 1.0)] * 50 + [(1.0, 0.0)] * 50
    assert F.logistic(data) == pytest.approx([math.log(4), -math.log(4)], abs=1e-4)


def test_committed_artifacts_are_aggregate_only():
    p = json.loads((HERE / "params.json").read_text())
    assert 0 < p["lam_player"] <= 1 and set(p["r"]) >= {"receptions", "anytime_td"}
    rep = (HERE / "holdout_report.json").read_text()
    assert "price" not in rep.replace("p2s1_overlap", "") or "NO_DATA" in rep
    assert '"pid"' not in rep and "player_id" not in rep
    assert json.loads(rep)["status"] == U.STATUS


def test_yard_integer_push_and_neighboring_half_lines():
    means = {"ryd": 45.0}
    over, push = U.prob_over("rush_yds", means, 45, P)
    below, no_push_below = U.prob_over("rush_yds", means, 44.5, P)
    above, no_push_above = U.prob_over("rush_yds", means, 45.5, P)
    assert push > 0
    assert no_push_below == no_push_above == 0
    assert over == pytest.approx(above)
    assert over + push == pytest.approx(below)
    assert 0 < 1 - over - push < 1


def test_yards_at_nonpositive_line_fail_closed_without_signed_tail_fit():
    for line in (-1.5, -1, -0.5, 0):
        with pytest.raises(U.NoData, match="SIGNED_YARD_TAIL"):
            U.prob_over("rush_yds", {"ryd": 4.0}, line, P)
    assert U.prob_over("rush_yds", {"ryd": 4.0}, 0.5, P)[1] == 0


def test_cli_yard_tail_and_nonfinite_lines_do_not_abort_board():
    e = C.engine_before(league(6), 2024, 7, P)
    lines = [{"player": "wr", "team": "AAA", "market": "Rec Yds", "line": n}
             for n in ("nan", "inf", "-0.5", "45", "45.5")]
    out = C.price_rows(e, lines, P)
    assert [r["status"] for r in out[:3]] == ["BAD_LINE", "BAD_LINE", "NO_MODEL: SIGNED_YARD_TAIL"]
    assert all(r["status"] == "PROJECTED" for r in out[3:])
    assert out[3]["p_push"] > 0 and out[4]["p_push"] == 0


def _td_league(rtd_rb, weeks=8):
    rows = []
    for w in range(1, weeks + 1):
        rows += [row("qb", 2024, w, pos="QB", att=35, cmp=22, pyd=250, ptd=2, car=6, ryd=30, rtd=rtd_rb(w)),
                 row("rb", 2024, w, pos="RB", car=20, ryd=85, rtd=0, tgt=3, rec=2, ycd=15)]
    return U.attach(rows, {(r["game_id"], p): (2, 0) for r in rows for p in ("qb", "rb")},
                    {(r["game_id"], "AAA"): (4, 4) for r in rows})


def test_td_skill_off_by_default_and_frozen_params_unchanged():
    assert "td_skill" not in U.DEFAULT
    e = U.Engine(P)
    for wk in U.by_week(_td_league(lambda w: 1)):
        e.update(wk)
    m, f = e.project("qb")
    td = P["td"]
    assert m["rtd"] == pytest.approx(td["b_rz_r"] * f["rz_car_exp"] + td["b_r"] * m["car"])


def test_td_skill_lifts_a_goal_line_scorer_and_shrinks_toward_one():
    p = copy.deepcopy(P); p["td_skill"] = {"k_r": 3.0, "k_c": 5.0}
    def proj(params, fn):
        e = U.Engine(params)
        for wk in U.by_week(_td_league(fn)):
            e.update(wk)
        return e.project("qb")[0]["rtd"], e.project("rb")[0]["rtd"]
    base_qb, base_rb = proj(P, lambda w: 1)
    qb, rb = proj(p, lambda w: 1)
    assert qb > base_qb          # scores every week on few carries -> lifted
    assert rb < base_rb          # zero TDs on heavy usage -> shrunk down, never below 0
    assert rb > 0
    p2 = copy.deepcopy(p); p2["td_skill"] = {"k_r": 1e9, "k_c": 1e9}
    assert proj(p2, lambda w: 1)[0] == pytest.approx(base_qb)   # infinite shrinkage = off


def test_td_skill_reads_only_prior_weeks():
    p = copy.deepcopy(P); p["td_skill"] = {"k_r": 3.0, "k_c": 5.0}
    rows = _td_league(lambda w: 1)
    base = C.engine_before(rows, 2024, 6, p).project("qb")
    tampered = copy.deepcopy(rows)
    for r in tampered:
        if r["week"] >= 6:
            r["rtd"] = 0
    assert C.engine_before(tampered, 2024, 6, p).project("qb") == base


def test_pass_prop_without_attempt_projection_is_blocked():
    """A projection that carries no attempt count must not price a passing prop."""
    class NoAtt:
        meta = {"1": {"name": "Some QB", "team": "AAA"}}
        def project(self, pid, team):
            return {"pyd": 240.0, "ryd": 10.0}, {}
    for att_missing in (NoAtt(),):
        r = C.price_rows(att_missing, [{"player": "Some QB", "team": "AAA", "market": "pass attempts", "line": "28.5"}], P)
        assert r[0]["status"] == "BLOCKED_QB_ATTEMPT_SHARE"
        assert "p_over" not in r[0]
