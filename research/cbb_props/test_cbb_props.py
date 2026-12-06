import math, sys
from datetime import date
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import engine as E  # noqa: E402


def _box():
    rows = []
    for gi, d in enumerate([date(2026, 11, 20), date(2026, 11, 22), date(2026, 11, 24), date(2026, 11, 26),
                            date(2026, 12, 4)]):
        for aid, mins, pts, dnp in ((1, 30, 15, False), (2, 20, 6, False), (3, 10, 2, gi == 3)):
            rows.append(dict(game_id=100 + gi, game_date=d, game_date_time=pd.Timestamp(d, tz="UTC"), athlete_id=aid,
                             athlete_display_name={1: "Ann Guard", 2: "Bo Wing", 3: "Cy Post"}[aid], team_id=7, minutes=0.0 if dnp else float(mins),
                             points=0.0 if dnp else float(pts), rebounds=5.0, assists=2.0,
                             three_point_field_goals_made=1.0, did_not_play=dnp))
    return pd.DataFrame(rows)


def test_point_in_time_excludes_slate_day_and_later():
    h = E.history(_box(), date(2026, 12, 4))
    assert h.game_date.max() == date(2026, 11, 26)


def test_absent_in_latest_team_game_is_not_priced():
    b = _box(); h = E.history(b, date(2026, 12, 4))
    st, why = E.team_state(h, 7, E.league_rates(h))
    assert why is None and st[1]["status"] == "OK" and st[3]["status"].startswith("AVAILABILITY_UNCERTAIN")


def test_minutes_and_mean():
    b = _box(); h = E.history(b, date(2026, 12, 4))
    st, _ = E.team_state(h, 7, E.league_rates(h))
    assert math.isclose(st[1]["minutes"], 30.0)
    # K_MIN=50 shrinks 0.5 pts/min toward the league rate
    lg = E.league_rates(h)["points"]
    assert math.isclose(st[1]["rate"]["points"], (60 + 50 * lg) / (120 + 50))


def test_nb_matches_poisson_at_phi_1_and_is_monotone():
    p = E._nb_sf(4.0, 1.0, 3)
    pois = 1 - sum(math.exp(-4) * 4 ** k / math.factorial(k) for k in range(3))
    assert math.isclose(p, pois, rel_tol=1e-9)
    assert E._nb_sf(10, 3.8, 8) > E._nb_sf(10, 3.8, 12) > E._nb_sf(10, 3.8, 16)
    assert E._nb_sf(10, 3.8, 0) == 1.0


def test_milestones_and_market_names():
    assert E.milestone("15+") == 15 and E.milestone("15") == 15 and E.milestone("14.5") == 15
    assert E.market_key("Pts + Reb + Ast") == ("points", "rebounds", "assists")
    assert E.market_key("Threes") == E.market_key("3-Pointers Made") == ("three_point_field_goals_made",)
    assert E.market_key("Steals") is None


def test_price_row_statuses_never_drop():
    b = _box(); h = E.history(b, date(2026, 12, 4))
    st, _ = E.team_state(h, 7, E.league_rates(h))
    phi = {"points": 3.8, "rebounds": 1.7}
    row = dict(player="Ann Guard", team="X", game="A @ B", market="Points", line="15+", over_price="-120",
               under_price="", capture_time_ct="09:00 CT")
    x = E.price_row(row, {7: st}, [7], phi, {})
    assert x["status"] == "PRICED" and x["market_basis"] == "ONE_SIDED_VIG_INCLUDED_NO_DEVIG"
    assert x["p_model_r"] is None and x["arm_r"] == "NOT_AVAILABLE_NO_PIT_SNAPSHOT"
    assert E.price_row(dict(row, player="Cy Post"), {7: st}, [7], phi, {})["status"] == "NO_MODEL"
    assert E.price_row(dict(row, player="Nobody"), {7: st}, [7], phi, {})["reason"] == "PLAYER_NOT_MATCHED"
    assert E.price_row(dict(row, market="Steals"), {7: st}, [7], phi, {})["reason"] == "MARKET_NOT_MODELLED"
    assert E.price_row(dict(row, over_price=""), {7: st}, [7], phi, {})["status"] == "NO_PRICE"


def test_reconcile_adds_arm_r_and_leaves_arm_u():
    b = _box(); h = E.history(b, date(2026, 12, 4))
    st, _ = E.team_state(h, 7, E.league_rates(h))
    u = {a: dict(p["mean"]) for a, p in st.items()}
    k = E.reconcile(st, 40.0, 1.1)
    ok = [p for p in st.values() if p["status"] == "OK"]
    assert math.isclose(sum(p["mean_r"]["points"] for p in ok), 40.0)
    assert all(st[a]["mean"] == u[a] for a in st) and k > 0
    assert math.isclose(st[1]["mean_r"]["rebounds"], st[1]["mean"]["rebounds"] * 1.1)


def test_prefix_name_fallback_is_narrow():
    assert E._prefix_match("Dez Lindsay", "Dezdrick Lindsay")
    assert not E._prefix_match("Dez Lindsay", "Dezdrick Lindsey")
    assert not E._prefix_match("Al Smith", "Alan Smith")  # first name under 3 letters
    assert not E._prefix_match("Lindsay", "Dez Lindsay")


def test_accents_fold_not_drop():
    assert E.pname("Amaël L'Etang") == E.pname("Amael L'Etang") == "amael letang"


def _grade_case(tmp_path, box_rows):
    import json
    from datetime import date
    import pandas as pd
    import props
    priced = dict(slate_date_ct="2026-12-05", rows=[dict(status="PRICED", athlete_id=1, espn_team_id=10, market="Points",
                                                         milestone=18)])
    (tmp_path / "p.json").write_text(json.dumps(priced))
    base = dict(athlete_id=1, team_id=10, did_not_play=False, minutes=30.0, points=0)
    pd.DataFrame([dict(base, **r) for r in box_rows]).to_parquet(tmp_path / "b.parquet")
    return props.grade(tmp_path / "p.json", tmp_path / "b.parquet")["rows"][0]


def test_grade_never_uses_next_day_game(tmp_path):
    from datetime import date, datetime
    import pandas as pd
    ts = lambda s: pd.Timestamp(s).tz_convert("America/New_York")
    nxt = dict(game_id=2, game_date=date(2026, 12, 6), game_date_time=ts("2026-12-06T18:00Z"), points=30)
    late = dict(game_id=1, game_date=date(2026, 12, 6), game_date_time=ts("2026-12-06T05:30Z"), points=10)  # 23:30 CT Dec 5
    r = _grade_case(tmp_path, [nxt, late])
    assert r["grade"] == "GRADED" and r["actual"] == 10 and r["outcome"] == 0.0
    r = _grade_case(tmp_path, [nxt])            # slate game not in the box yet: the next-day game must not grade it
    assert r["grade"] == "NO_FINAL_BOX_YET" and r["outcome"] is None
    twin = dict(late, game_id=3)
    assert _grade_case(tmp_path, [late, twin])["grade"] == "AMBIGUOUS_GAME_NOT_GRADED"
