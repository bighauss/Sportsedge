"""Adversarial regressions for the results converter and the input folder. Made-up games, no prices."""
import shutil
from datetime import datetime, timezone

import pandas as pd
import pytest

from research.nfl_unified import build_results as BR
from research.nfl_unified.test_nfl_unified_board import START, WEEK, built, edit as slate, event, folder, go, name, world  # noqa: F401
from sportsedge.sim.draws import NoModel

CAPTURED = datetime(2024, 9, 25, tzinfo=timezone.utc)


@pytest.fixture
def files(world, tmp_path):  # noqa: F811
    return shutil.copytree(world[0], tmp_path / "data"), world[2], world[3]


def events(home, away, start=START, players=("WR1", "D10")):
    return [{"event_id": f"{away}@{home}", "home": home, "away": away, "start_utc": start,
             "player_ids": {f"{home}:{BR.A.ENT.person(name(home, p))}" for p in players}}]


def edit(path, change):
    t = pd.read_parquet(path)
    change(t).to_parquet(path)


def test_whole_files_give_the_game(files):
    data, h, a = files
    doc, left = BR.build(data, 2024, WEEK, events(h, a), CAPTURED)
    assert left == [] and len(doc["events"]) == 1


@pytest.mark.parametrize("which", ["home", "away", "both"])
def test_weekly_stats_not_yet_published_for_a_club_are_not_zeros(files, which):
    """Snap counts and play-by-play can be up before the weekly stats: nobody then has 'zero of everything'."""
    data, h, a = files
    gone = {"home": [h], "away": [a], "both": [h, a]}[which]
    edit(data / "spw_2024.parquet", lambda t: t[~t.team.isin(gone)])
    doc, left = BR.build(data, 2024, WEEK, events(h, a), CAPTURED)
    assert (doc["events"], left) == ([], [f"{a}@{h}"])


@pytest.mark.parametrize("keep", [0, 3])
def test_snap_counts_for_one_club_do_not_call_the_other_club_absent(files, keep):
    data, h, a = files
    edit(data / "snaps_2024.parquet", lambda t: pd.concat([t[~t.pfr_player_id.str.startswith("pfr" + a)], t[t.pfr_player_id.str.startswith("pfr" + a)].head(keep)]))
    e = BR.build(data, 2024, WEEK, events(h, a), CAPTURED)[0]["events"][0]
    assert not [k for k, v in e["players"].items() if v.get("participated") is False]


def test_play_by_play_cut_short_is_not_a_game(files):
    data, h, a = files

    def cut(t):
        g = t[t.game_id == t[t.game_id.str.endswith(f"_{a}_{h}")].game_id.iat[-1]]
        scored = g[(g.total_home_score.diff() > 0) | (g.total_away_score.diff() > 0)]
        return t.drop(g[g.play_id >= scored.play_id.max()].index)
    edit(data / "pbp_2024.parquet", cut)
    doc, left = BR.build(data, 2024, WEEK, events(h, a), CAPTURED)
    assert (doc["events"], left) == ([], [f"{a}@{h}"])


def test_one_game_logged_at_two_start_times_is_one_result(files, tmp_path, monkeypatch):
    data, h, a = files
    f = lambda start, pid: ({}, dict(kind="FORECAST", sport="NFL", event_id=f"{a}@{h}", home=h, away=a, start_utc=start, player_id=pid))  # noqa: E731
    ids = [f"{h}:{BR.A.ENT.person(name(h, p))}" for p in ("WR1", "WR2")]
    monkeypatch.setattr(BR.L, "read", lambda path: [f(START, ids[0]), f("2024-09-24T17:05:00Z", ids[1])])
    ev = BR.logged_events("log")
    doc, _ = BR.build(data, 2024, WEEK, ev, CAPTURED)
    assert [e["event_id"] for e in doc["events"]] == [f"{a}@{h}"]
    assert set(ids) <= set(doc["events"][0]["players"])


@pytest.mark.parametrize("out, code", [
    (lambda h: {"WSH": ["Any Body"]}, "OUT_TEAM_NOT_THIS_WEEK:WSH"),               # nflverse spells it WAS
    (lambda h: {f" {h}": ["Any Body"]}, "OUT_TEAM_NOT_THIS_WEEK: "),
    (lambda h: ["Any Body"], "OUT_LIST_NOT_READABLE"),
    (lambda h: {h: "Any Body"}, "OUT_LIST_NOT_READABLE")])
def test_an_out_list_nobody_would_read_is_refused(event, folder, out, code):  # noqa: F811
    """A club code that matches nothing was skipped, and the man ruled out was projected as usual."""
    slate(folder, out=out(event["home"]))
    with pytest.raises(NoModel, match=code):
        go(event, folder, n=50)


def test_empty_out_lists_are_fine(event, folder):  # noqa: F811
    for v in (None, {}, {event["home"]: []}):
        slate(folder, out=v)
        assert go(event, folder, n=50).n == 50
