"""The board adapter, its dated inputs and the results converter, on made-up seasons. No download, no real price."""
from datetime import timedelta
import json
import pickle

import numpy as np
import pandas as pd
import pytest

from research.cfb_drive_sim import adapter as A, data, inputs as I, results as Z
from research.cfb_drive_sim.test_cfb_drive_players import LG, TP
from research.cfb_drive_sim.test_cfb_drive_sim import params  # noqa: F401  (fixture)
from sportsedge.sim import NoModel, engines
from sportsedge.validation import forecast_grade as G, forecast_log as L, forecast_report as FR
from tools import run_sim_board as R

T = [f"{x} Tech" for x in ("Alder", "Birch", "Cedar", "Dogwood", "Elm", "Fir", "Ginkgo", "Hazel", "Ivy", "Juniper")]
THROUGH, BOWL, CFP = "2025-12-10T12:00:00Z", "2025-12-13T20:00:00Z", "2026-01-01T21:00:00Z"
COMB = {"s": {"cols": ["Apts", "H"], "coef": [.08, .3], "icpt": 0.0}, "spp": {"cols": ["Aspp"], "coef": [1.0], "icpt": 0.0}}
PLAYERS = (("Quin Back", dict(pa=30, py=230)), ("Rudy Runner", dict(ra=20, ry=95, rt=1)), ("Wes Wide", dict(rc=9, cy=140, ct=2)),
           ("Sam Slot", dict(rc=10, cy=90)))


def write(root, late_change=False):
    """Three seasons of SportsDataverse-shaped files, the last with a bowl and a January game still to come in the cut."""
    rng = np.random.default_rng(5)
    root.mkdir()
    for y in (2023, 2024, 2025):
        S, Q, D, B, X = [], [], [], [], []
        slate = [(w, i, pd.Timestamp(f"{y}-09-06T17:00:00Z") + pd.Timedelta(days=7 * w), False) for w in range(12) for i in range(5)]
        if y == 2025:
            slate += [(12, 0, pd.Timestamp(BOWL), True), (13, 1, pd.Timestamp(CFP), True)]
        for w, i, at, neutral in slate:
            gid, order = y * 1000 + w * 10 + i, np.roll(np.arange(1, 10), w)
            h, a = (10, int(order[0])) if i == 0 else (int(order[i]), int(order[9 - i]))
            if w % 2:
                h, a = a, h
            q = {t: rng.choice([0, 3, 7, 10], 4) + (h == t) for t in (h, a)}
            q[h][0] += 7 if q[h].sum() == q[a].sum() else 0
            if late_change and w > 11:
                q[h][:] += 40
            S.append(dict(game_id=gid, season=y, week=w, season_type="regular", start_date=at.isoformat(), neutral_site=neutral, status="STATUS_FINAL",
                          home_id=h, away_id=a, home_team=T[h - 1], away_team=T[a - 1], home_abbreviation=T[h - 1][:4].upper(),
                          away_abbreviation=T[a - 1][:4].upper(), home_division="fbs", away_division="fbs",
                          home_points=float(q[h].sum()), away_points=float(q[a].sum()), home_winner=q[h].sum() > q[a].sum(), away_winner=q[h].sum() < q[a].sum()))
            for t in (h, a):
                Q += [dict(game_id=gid, team_id=t, period=k + 1, value=str(v), season=y) for k, v in enumerate(q[t])]
                X += [dict(game_id=gid, pos_team=t, home=h, EPA=float(rng.normal(0, 1)), success=k % 2, yards_gained=5, rush=k % 2, sack=0, period=1,
                           pos_score_diff_start=0, play_type="Rush", **{"pass": 1 - k % 2}) for k in range(30)]
                for n, (name, v) in enumerate(PLAYERS):
                    row = dict(game_id=gid, team_id=t, athlete_id=t * 100 + n, athlete_name=f"{name} {T[t - 1].split()[0]}", season=y)
                    if "pa" in v:
                        B.append(dict(row, category="passing", passingYards="230", passingTouchdowns="2", interceptions="1", **{"completions/passingAttempts": "19/30"}))
                    if "ra" in v:
                        B.append(dict(row, category="rushing", rushingAttempts="20", rushingYards="95", rushingTouchdowns="1"))
                    if "rc" in v:
                        B.append(dict(row, category="receiving", receptions=str(v["rc"]), receivingYards=str(v["cy"]), receivingTouchdowns=str(v.get("ct", 0))))
            for k in range(24):
                D.append(dict(drive_id=f"{gid}{k}", team_id=float((h, a)[k % 2]), result=str(rng.choice(["TD", "FG", "PUNT", "INT"])), yards=40, offensive_plays=16,
                              start_period=k // 6 + 1, start_yard_line=70 if k % 2 else 30, start_clock=f"{15 - 2 * (k % 6)}:00", time_elapsed="2:00", game_id=gid, season=y))
        box = pd.DataFrame(B)
        for c in [c for m in (Z.FIELDS, Z.RETURN_TDS, Z.DEF_TDS) for _, c in m] + ["fieldGoalsMade/fieldGoalAttempts", "extraPointsMade/extraPointAttempts"]:
            box[c] = box.get(c)
        for t, d in zip(I.TABLES, (pd.DataFrame(S), pd.DataFrame(Q), pd.DataFrame(D), pd.DataFrame(X)[data.PBP_COLS], box)):
            d.to_parquet(root / f"{t}_{y}.parquet")
    return root


@pytest.fixture(scope="module")
def made(tmp_path_factory, params):  # noqa: F811
    """(raw folder, params folder, prepared folder); the pins are swapped for the made-up parameters."""
    top = tmp_path_factory.mktemp("cfb")
    p = top / "params"
    p.mkdir()
    for v in ("v1", "v2"):
        (p / f"cfb_drive_sim_{v}_tables.pkl").write_bytes(pickle.dumps({"tables": params, "combiner": COMB}))
    (p / "cfb_player_params_2021_2024.json").write_text(json.dumps({"team": TP, "league": LG}))
    mp = pytest.MonkeyPatch()
    mp.setattr(I, "FROZEN", {f.name: I.sha(f) for f in p.iterdir()})
    mp.setitem(engines.ENGINES, "cfb_drive_sim", "research.cfb_drive_sim.adapter:ENGINE")
    mp.setitem(engines.ENGINES, "cfb_drive_sim_v2", "research.cfb_drive_sim.adapter:ENGINE_V2")
    raw = write(top / "raw")
    I.prepare(raw, p, top / "in", season=2025, through=THROUGH)
    yield raw, p, top / "in"
    mp.undo()


def fixture_game(raw, start):
    s = pd.read_parquet(raw / "sched_2025.parquet")
    return s[pd.to_datetime(s.start_date, utc=True) == pd.Timestamp(start)].iloc[0]


def event(raw, start=BOWL, swap=False, now=None, players=()):
    g = fixture_game(raw, start)
    h, a = (g.away_team, g.home_team) if swap else (g.home_team, g.away_team)
    now = now or (I.utc(THROUGH) + timedelta(days=2)).isoformat()
    return {"sport": "CFB", "event_id": "e", "home": h, "away": a, "start_utc": start, "now_utc": now, "players": list(players)}


def lineups(folder, teams, asof=THROUGH):
    (folder / "lineups.json").write_text(json.dumps({"as_of_utc": asof, "source": "test", "teams": teams}))


def qb(t):
    return "Quin Back " + t.split()[0]


def refusal(ev, folder, **k):
    with pytest.raises(NoModel) as e:
        A.simulate(ev, n=200, seed=1, inputs=folder, **k)
    return str(e.value)


def test_results_after_the_cut_change_nothing(made, tmp_path):
    raw, p, folder = made
    other = write(tmp_path / "raw", late_change=True)
    I.prepare(other, p, tmp_path / "in", season=2025, through=THROUGH)
    a, b = (A.simulate(event(raw), n=2000, seed=3, inputs=f) for f in (folder, tmp_path / "in"))
    assert a.digest() == b.digest() and a.model_version == "cfb_drive_sim_v1" and a.asof_utc == I.utc(THROUGH).isoformat()
    s = pd.read_parquet(folder / "sched_2025.parquet")
    assert s.home_points.isna().sum() == 2 and not pd.read_parquet(folder / "pbox_2025.parquet").game_id.ge(2025120).any()


def test_a_later_result_left_in_the_folder_is_refused(made, tmp_path):
    raw, p, _ = made
    I.prepare(raw, p, tmp_path / "in", season=2025, through="2025-12-20T12:00:00Z")
    m = json.loads((tmp_path / "in/manifest.json").read_text())
    (tmp_path / "in/manifest.json").write_text(json.dumps(dict(m, data_through_utc=I.utc(THROUGH).isoformat())))
    assert refusal(event(raw), tmp_path / "in") == "FUTURE_DATED_INPUT:sched_2025.parquet"


def test_missing_changed_stale_and_future_inputs_are_named(made, tmp_path):
    raw, p, folder = made
    assert refusal(event(raw), None) == "MISSING_INPUT:inputs folder" and refusal(event(raw), tmp_path) == "MISSING_INPUT:manifest.json"
    assert refusal(event(raw, now="2025-12-10T11:00:00Z"), folder) == "FUTURE_DATED_INPUT:manifest.json"
    assert refusal(event(raw, CFP, now="2025-12-30T12:00:00Z"), folder) == "STALE_INPUT:manifest.json"
    assert refusal(event(raw), folder, version="v2") == "MISSING_INPUT:cfb_recruits_2022.parquet"
    I.prepare(raw, p, tmp_path / "in", season=2025, through=THROUGH)
    (tmp_path / "in/pbp_2025.parquet").write_bytes((tmp_path / "in/pbp_2024.parquet").read_bytes())
    assert refusal(event(raw), tmp_path / "in") == "INPUT_CHANGED:pbp_2025.parquet"
    (tmp_path / "in/pbp_2025.parquet").unlink()
    assert refusal(event(raw), tmp_path / "in") == "MISSING_INPUT:pbp_2025.parquet"


def test_other_parameters_and_an_unfinished_download_are_refused(made, tmp_path):
    raw, p, _ = made
    bad = tmp_path / "params"
    bad.mkdir()
    for f in p.iterdir():
        (bad / f.name).write_bytes(f.read_bytes() + (b" " if "v1" in f.name else b""))
    I.prepare(raw, bad, tmp_path / "a", season=2025, through=THROUGH)
    assert refusal(event(raw), tmp_path / "a") == "NOT_THE_FROZEN_PARAMS:cfb_drive_sim_v1_tables.pkl"
    I.prepare(raw, p, tmp_path / "in", season=2025, through=THROUGH)
    old = tmp_path / "old"                            # a file downloaded two weeks before the time it claims
    old.mkdir()
    for f in raw.iterdir():
        (old / f.name).write_bytes(f.read_bytes())
    s = pd.read_parquet(old / "sched_2025.parquet")
    s.loc[s.week >= 10, ["home_points", "away_points", "status"]] = None
    s.to_parquet(old / "sched_2025.parquet")
    I.prepare(old, p, tmp_path / "b", season=2025, through=THROUGH)
    assert refusal(event(raw), tmp_path / "b") == "STALE_INPUT:sched_2025.parquet"


def test_neutral_bowl_reads_the_same_in_either_listing_order(made):
    raw, _, folder = made
    a, b = (A.simulate(event(raw, swap=x), n=6000, seed=2, inputs=folder) for x in (False, True))
    gap = [float((d.col("HOME", "POINTS") - d.col("AWAY", "POINTS")).mean()) for d in (a, b)]
    assert abs(gap[0] + gap[1]) < 1.2
    g = fixture_game(raw, BOWL)
    s = pd.read_parquet(raw / "sched_2025.parquet").assign(start=lambda x: pd.to_datetime(x.start_date, utc=True), neutral_site=False)
    e = event(raw, swap=True)
    with pytest.raises(NoModel, match="HOME_AWAY_REVERSED"):
        I.find_game(s, I.teams(s), e)
    assert I.find_game(s, I.teams(s), event(raw))[0].game_id == g.game_id


def test_a_january_game_keeps_its_season_rules_and_home_edge_only_on_campus(made, monkeypatch, tmp_path):
    raw, p, folder = made
    seen = []
    monkeypatch.setattr(A.X, "run_game", lambda t, pp, lg, x, sides, **k: seen.append(x) or (_ for _ in ()).throw(NoModel("STOP")))
    monkeypatch.setattr(I, "MAX_AGE", timedelta(days=60))
    monkeypatch.setattr(I.Inputs, "check_dates", lambda *a: None)
    assert refusal(event(raw, CFP, now="2025-12-31T12:00:00Z"), folder) == "STOP"
    assert seen[0]["season"] == 2025 and seen[0]["neutral"] is True and I.season_of(I.utc(CFP)) == 2025
    (tmp_path / "raw").mkdir()                          # the same game as a playoff round at the home team's stadium
    for f in raw.iterdir():
        (tmp_path / "raw" / f.name).write_bytes(f.read_bytes())
    pd.read_parquet(raw / "sched_2025.parquet").assign(neutral_site=False).to_parquet(tmp_path / "raw/sched_2025.parquet")
    I.prepare(tmp_path / "raw", p, tmp_path / "in", season=2025, through=THROUGH)
    assert refusal(event(raw, CFP, now="2025-12-31T12:00:00Z"), tmp_path / "in") == "STOP"
    edge = [x["s_home"] - x["s_away"] for x in seen]
    assert seen[1]["neutral"] is False and edge[1] - edge[0] == pytest.approx(.3, abs=.01)
    from research.cfb_drive_sim import drive_sim
    assert drive_sim.ot_rule(seen[0]["season"]) == (2, 3)


def test_started_games_unknown_teams_and_other_seasons_are_refused(made):
    raw, _, folder = made
    e = event(raw)
    assert refusal(dict(e, now_utc="2025-12-13T20:00:00Z"), folder) == "GAME_ALREADY_STARTED"
    late = dict(e, now_utc="2025-12-13T21:00:00Z", start_utc="2025-12-13T22:00:00Z")       # the board's clock is behind the schedule's
    assert refusal(late, folder) == "GAME_ALREADY_STARTED"
    assert refusal(dict(e, home="Nowhere State"), folder).startswith("TEAM_NOT_FBS_OR_NOT_RECOGNISED")
    assert refusal(dict(e, start_utc="2026-09-12T20:00:00Z"), folder) == "INPUTS_ARE_FOR_ANOTHER_SEASON"
    assert refusal(dict(e, start_utc=""), folder) == "START_TIME_REQUIRED"


def prop(j, name):
    return j.cfb_players[A.resolve_player({"player": name})]


def test_players_need_a_named_starting_quarterback(made, tmp_path):
    raw, p, _ = made
    folder = tmp_path / "in"
    I.prepare(raw, p, folder, season=2025, through=THROUGH)
    e = event(raw)
    home, away = e["home"], e["away"]
    who = [x + " " + t.split()[0] for t in (home, away) for x in ("Quin Back", "Wes Wide")]
    e["players"] = who + [home + " D/ST", "Nobody Known"]

    def names():
        j = A.simulate(e, n=300, seed=1, inputs=folder)
        return j, [prop(j, w) for w in who]
    assert names()[1] == ["MISSING_INPUT:lineups.json"] * 4
    lineups(folder, {home: {"qb": qb(home)}})
    j, got = names()
    assert got[0].isdigit() and got[1].isdigit() and got[2:] == ["STARTING_QB_NOT_NAMED"] * 2
    assert prop(j, home + " D/ST") == "HOME_DST" and prop(j, "Nobody Known") == "STARTING_QB_NOT_NAMED"
    assert all((j.col(k[0], k[1], k[2]) >= 0).all() for k in j.keys() if k[1] == "PASS_ATT")
    for teams, why in (({home: {"qb": "New Kid"}}, "STARTING_QB_NOT_IN_BOX_ROWS"), ({home: {"qb": qb(home), "out": [qb(home)]}}, "STARTING_QB_IS_LISTED_OUT"),
                       ({home: {"qb": qb(home), "out": ["Typo Name"]}}, "OUT_NAME_NOT_IN_BOX_ROWS"), ({home: {"out": []}}, "STARTING_QB_NOT_NAMED")):
        lineups(folder, teams)
        assert names()[1][0] == why
    lineups(folder, {home: {"qb": qb(home), "out": [who[1]]}})
    assert names()[1][:2] == [got[0], "PLAYER_LISTED_OUT"]
    for asof, why in (("2025-12-13T12:00:00Z", "FUTURE_DATED_INPUT"), ("2025-12-01T12:00:00Z", "STALE_INPUT")):
        lineups(folder, {home: {"qb": qb(home)}}, asof)
        assert names()[1] == [why + ":lineups.json"] * 4


def test_board_to_report(made, tmp_path):
    """Board, draws, prices, log, results file, grade, report: everything stays HELD on one origin."""
    raw, p, _ = made
    folder, log = tmp_path / "in", tmp_path / "log.sqlite3"
    I.prepare(raw, p, folder, season=2025, through=THROUGH)
    e = event(raw)
    lineups(folder, {t: {"qb": qb(t)} for t in (e["home"], e["away"])})
    tmp_path.chmod(0o700)
    base = dict(sport="CFB", home=e["home"], away=e["away"], tip_utc=BOWL, captured_utc="2025-12-13T19:00:00Z", period="FG", player="", line="",
                price_a=-110, price_b=-110, source_sha256="a" * 64)
    wide = "Wes Wide " + e["home"].split()[0]
    rows = [dict(base, market="Moneyline"), dict(base, market="Total", line=44.5), dict(base, market="Receiving Yards", player=wide, line=60.5),
            dict(base, market="Anytime TD", player=wide, price_a=105, price_b=""), dict(base, market="Receiving Yards", player="Nobody Known", line=10.5)]
    now = I.utc(BOWL) - timedelta(minutes=5)
    out = {v: R.run(rows, sport="CFB", engine=v, book="DraftKings", log=log, n=2000, seed=7, inputs=folder, now=now)["receipt"]
           for v in ("cfb_drive_sim", "cfb_drive_sim_v2")}
    c = out["cfb_drive_sim"]["counts"]
    assert c["PRICED"] == 4 and c["NO_MODEL"] == 1 and out["cfb_drive_sim"]["reasons"] == {"NO_MODEL PLAYER_NOT_IN_BOX_ROWS": 1}
    assert out["cfb_drive_sim_v2"]["events"][0]["reason"] == "MISSING_INPUT:cfb_recruits_2022.parquet"        # never falls back to v1
    doc, missing = Z.build(raw, 2025, Z.log_events(log), "2025-12-20T00:00:00Z")
    (tmp_path / "res.json").write_text(json.dumps(doc))
    src, g = G.load_results(tmp_path / "res.json"), fixture_game(raw, BOWL)
    assert missing == {} and doc["origin"] == "ESPN" and doc["events"][0]["home_score"] == g.home_points
    counts = G.grade(log, [src])["counts"]
    assert set(counts) <= {"HELD:SECOND_SOURCE_MISSING", "HELD:NO_USABLE_RESULT"} and counts["HELD:SECOND_SOURCE_MISSING"] >= 6
    fc = [d for _, d in L.read(log) if d["kind"] == "FORECAST"]
    yards = next(G._settle(d, src)[0] for d in fc if d["market"] == "rec_yds" and d["side"] == "OVER")
    assert (yards.result, yards.graded_value) == ("W", 140)
    assert FR.text(FR.report(L.read(log)))


def box_rows(**extra):
    base = dict.fromkeys([c for m in (Z.FIELDS, Z.RETURN_TDS, Z.DEF_TDS) for _, c in m] + ["completions/passingAttempts", "fieldGoalsMade/fieldGoalAttempts",
                                                                                         "extraPointsMade/extraPointAttempts"])
    r = [dict(base, athlete_id=1, athlete_name="Q B", team_id=9, category="passing", passingYards="200", passingTouchdowns="1", interceptions="0",
              **{"completions/passingAttempts": "15/25"}),
         dict(base, athlete_id=2, athlete_name="W R", team_id=9, category="receiving", receptions="5", receivingYards="80", receivingTouchdowns="1"),
         dict(base, athlete_id=3, athlete_name="K K", team_id=9, category="kicking", **{"fieldGoalsMade/fieldGoalAttempts": "1/2", "extraPointsMade/extraPointAttempts": "1/1"}),
         dict(base, athlete_id=-9, athlete_name="Team", team_id=9, category="rushing", rushingAttempts="1", rushingYards="-1", rushingTouchdowns="0")]
    return pd.DataFrame(r + ([dict(r[1], **extra)] if extra else []))


def test_touchdowns_are_completed_only_when_the_score_leaves_no_room():
    done, open_ = Z.team_box(box_rows(), 10), Z.team_box(box_rows(), 16)
    assert sorted(done) == ["1", "2", "3"] and done["2"][1]["receiving_tds"] == 1 and done["1"][1]["rushing_tds"] == 0
    assert "rushing_tds" not in open_["1"][1] and open_["1"][1]["completions"] == 15 and "receptions" not in open_["1"][1]
    with pytest.raises(NoModel, match="DUPLICATE_PLAYER_ROW"):
        Z.team_box(box_rows(receivingYards="81"), 10)
