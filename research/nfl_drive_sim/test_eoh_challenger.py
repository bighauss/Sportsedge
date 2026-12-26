"""D2-EOH: equals PR #774's edit, leaves frozen D2 alone, and prices both on the same inputs (synthetic data)."""
import hashlib
import json
import sys
import types
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import drive_sim as D  # noqa: E402
import eoh_challenger as X  # noqa: E402
import test_drive_sim as T  # noqa: E402

PARAMS = json.loads((HERE / "params.json").read_text())["params"]
FROZEN = {"drive_sim.py": "8056a6e27362d6099b4c3246f29ba2f1fa9849089b10e0eb1114e6004cfd46e4", "params.json": "ef69f5cb4b19b11db56a59cfe71853d0be928a442af7921e0b458e9b39de51e9"}


SCHED = (b"season,week,gameday,gametime,home_team,away_team\n2026,16,2026-12-24,20:15,AAA,BBB\n"
         b"2026,16,2026-12-24,20:15,CCC,DDD\n2026,16,2026-12-20,13:00,AAA,DDD\n2026,17,2026-12-31,20:15,BBB,AAA\n"
         b"2026,16,2026-12-27,,CCC,AAA\n")


def _ctx(mod):
    eng = mod.Engine(PARAMS)
    for g in T._games():
        eng.add_game(g)
    return eng.context("AAA", "BBB", False, 2026)


def _pr774():
    """drive_sim.py with PR #774's two `break` lines, as text."""
    src = (HERE / "drive_sim.py").read_text()
    for old in ("            t -= el\n            k = nxt(k, cat, dp)\n", "            t -= max(el, 1.0)\n"):
        assert src.count(old) == 1
        first, rest = old.split("\n", 1)
        src = src.replace(old, f"{first}\n            if cat == \"EOH\":\n                break\n{rest}")
    mod = types.ModuleType("_pr774")
    mod.__file__ = str(HERE / "drive_sim.py")
    exec(compile(src, "pr774", "exec"), mod.__dict__)
    return mod


def test_frozen_files_are_unchanged():
    for name, want in FROZEN.items():
        assert hashlib.sha256((HERE / name).read_bytes()).hexdigest() == want, name


def test_challenger_equals_pr_774_draw_for_draw_and_frozen_copy_equals_frozen():
    frozen, eoh = X.engines()
    edited = _pr774()
    for rule in ("both_possess", "modified_sudden_death"):
        want = edited.simulate(_ctx(edited), 1500, 7, rule)
        got = eoh.D.simulate(_ctx(eoh.D), 1500, 7, rule)
        base = D.simulate(_ctx(D), 1500, 7, rule)
        assert got == want
        assert frozen.D.simulate(_ctx(frozen.D), 1500, 7, rule) == base
        assert got != base and any(o["ot"] for o in got)


def test_no_drive_follows_an_end_of_half_drive():
    _, eoh = X.engines()
    drive, seen = eoh.D._drive, []

    def spy(*a):
        out = drive(*a)
        seen.append((a[6], out[0], out[3]))     # time left, category, time used
        return out
    eoh.D._drive = spy
    eoh.D.simulate(_ctx(eoh.D), 300, 3, "both_possess")
    ends = [(left, used) for left, cat, used in seen if cat == "EOH"]
    assert ends and all(left == used for left, used in ends)


def test_both_engines_price_the_same_board_and_output_is_create_only(tmp_path, monkeypatch):
    games = T._games()
    for g in games:
        g["final"], g["season"] = True, 2019
    real = X.engines

    def patched():
        pair = real()
        for B in pair:
            monkeypatch.setattr(B.D, "load_games", lambda wh, freeze, seasons: (B.D.WH.as_of(wh, "pbp_2026", freeze), games)[1])
            monkeypatch.setattr(B.D, "WH", types.SimpleNamespace(as_of=lambda *a: (None, SCHED)))
        return pair
    monkeypatch.setattr(X, "engines", patched)
    monkeypatch.setattr(X, "SIMS", 400)
    clock = lambda s: monkeypatch.setattr(X, "_now", lambda: X.datetime.fromisoformat(s + "+00:00"))
    clock("2026-12-21T01:00:00")
    board, out = tmp_path / "b.csv", tmp_path / "o.json"
    board.write_text("home,away,market,period,side,line,price_a,price_b\nAAA,BBB,total,FG,game,30.5,-110,-110\n"
                     "ZZZ,BBB,total,FG,game,30.5,-110,-110\n")
    args = ["--wh", "x", "--board", str(board), "--freeze-utc", "2026-12-21T00:00:00Z", "--season", "2026", "--week", "16",
            "--out", str(out)]
    X.main(args)
    doc = json.loads(out.read_text())
    assert doc["label"] == "D2_EOH_EXPERIMENTAL_UNPROMOTED"
    assert doc["inputs"]["board_sha256"] == hashlib.sha256(board.read_bytes()).hexdigest()
    a, b = doc["frozen_d2"], doc["d2_eoh"]
    keys = ("home", "away", "market", "line", "price_a", "price_b", "market_a")
    assert [[r[k] for k in keys] for r in a["rows"]] == [[r[k] for k in keys] for r in b["rows"]]
    assert len(a["rows"]) == 1 and a["skipped"] == b["skipped"] and "ZZZ" in a["skipped"][0]["reason"]
    c = doc["d2_eoh_clock"]
    assert a["projected_points"] != b["projected_points"] != c["projected_points"]
    assert set(c["projected_points"]) == set(b["projected_points"]) and c["skipped"] == a["skipped"]
    assert set(a["projected_points"]) == set(b["projected_points"]) == {"BBB@AAA", "DDD@CCC"}   # no line needed
    with pytest.raises(FileExistsError):
        X.main(args)
    assert doc["created_utc"] == "2026-12-21T01:00:00Z" and set(doc["inputs"]["warehouse_sha256"]) == {"pbp_2026", "schedules"}
    assert doc["missed"] == [{"game": "DDD@AAA", "reason": "ALREADY_STARTED"}, {"game": "AAA@CCC", "reason": "KICKOFF_TIME_MISSING"}]
    args[-1] = str(tmp_path / "o2.json")
    for extra in (["--seed", "1"], ["--sims", "10"]):
        with pytest.raises(SystemExit):
            X.main(args + extra)
    clock("2026-12-25T01:16:00")                    # one minute after the last kickoff: backdating is refused
    with pytest.raises(Exception, match="NO_DATA: no unplayed"):
        X.main(args)
    clock("2026-12-20T00:00:00")
    with pytest.raises(SystemExit, match="EOH_FREEZE_IN_FUTURE"):
        X.main(args)
