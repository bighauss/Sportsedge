"""Synthetic tests for D1 (no live provider data)."""
import argparse, csv, datetime as dt, hashlib, json, sys
from pathlib import Path
import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import d1 as D  # noqa: E402


def games(n=400):
    out = []
    for i in range(n):
        s = [-7, -3, 0, 3, 7][i % 5]; T = 44
        m = [3, 7, -3, 10, 0, 14, -7, 1][i % 8]
        hp = 21 + m // 2 + (m % 2); ap = hp - m
        out.append(dict(season=2015, week=1, game_id=str(i), s=float(s), T=float(T), hp=hp, ap=ap))
    return out


def test_key_numbers_kept_and_push_excluded():
    M = D.Model(games())
    p, push, bw = M.alt_spread(-3.0, -3.0)              # home -3: push when margin == 3
    assert push > 0 and 0 < p < 1 and bw == 1.0
    p2, push2, _ = M.alt_spread(-3.0, -2.5)
    assert push2 == 0 and p2 >= p


def test_too_few_neighbours_is_no_model():
    M = D.Model(games(40))
    assert M.alt_spread(-3.0, -3.5)[0] is None


def rows(game="BUF Bills @ NE Patriots", extra=()):
    base = [dict(game=game, player="", team="", market="Spread", line="+8.5", over_price="-115", under_price="-105",
                 capture_utc="2026-12-13T17:00:00Z"),
            dict(game=game, player="", team="", market="Total", line="44.5", over_price="-110", under_price="-110",
                 capture_utc="2026-12-13T17:00:00Z")]
    return base + list(extra)


def test_price_capture_families_and_refusals():
    M = D.Model(games())
    ex = [dict(game="BUF Bills @ NE Patriots", player="", team="", market="Alternate Spread", line="+6.5",
               over_price="+126", under_price="-169", capture_utc="2026-12-13T17:00:00Z"),
          dict(game="BUF Bills @ NE Patriots", player="", team="BUF", market="Team Total", line="27.5",
               over_price="100", under_price="-130", capture_utc="2026-12-13T17:00:00Z"),
          dict(game="BUF Bills @ NE Patriots", player="", team="NE", market="Alt Team Total", line="20.5",
               over_price="+300", under_price="", capture_utc="2026-12-13T17:00:00Z"),
          dict(game="BUF Bills @ NE Patriots", player="", team="KC", market="Team Total", line="20.5",
               over_price="-110", under_price="-110", capture_utc="2026-12-13T17:00:00Z")]
    pr, rf = D.price_capture(M, rows(extra=ex))
    assert {r["family"] for r in pr} <= {"alt_spread", "team_total"}
    assert sorted(x["reason"] for x in rf) == ["ONE_SIDED_OR_INVALID_PRICE", "TEAM_NOT_IN_GAME"]
    dup = rows() + [dict(rows()[0], line="+9.5")] + ex[:1]
    pr, rf = D.price_capture(M, dup)
    assert not pr and rf[0]["reason"] == "NO_UNIQUE_MAIN_SPREAD"


def test_outcome_conventions():
    r = dict(family="alt_spread", line=6.5, home="NE", side="NE")
    assert D.outcome(r, 20, 26) == 1.0 and D.outcome(dict(r, line=6.0), 20, 26) is None
    t = dict(family="team_total", line=27.5, home="NE", side="BUF")
    assert D.outcome(t, 20, 28) == 1.0


def test_forward_gate(tmp_path, monkeypatch):
    monkeypatch.setattr(D, "load_games", lambda path, seasons: games())
    monkeypatch.setattr(D, "TRAIN_FINGERPRINT", D.train_fingerprint(games()))
    g = tmp_path / "games.csv"
    with open(g, "w", newline="") as f:
        w = csv.writer(f); w.writerow(["season", "game_id", "gameday", "gametime", "away_team", "home_team"])
        w.writerow(["2026", "2026_14_BUF_NE", "2026-12-13", "13:00", "BUF", "NE"])
    cap = tmp_path / "c.csv"
    ex = [dict(game="BUF Bills @ NE Patriots", player="", team="BUF", market="Team Total", line="27.5",
               over_price="100", under_price="-130", capture_utc="2026-12-13T17:00:00Z")]
    rs = rows(extra=ex)
    with open(cap, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rs[0])); w.writeheader(); w.writerows(rs)
    rec = tmp_path / "r.json"
    rec.write_text(json.dumps(dict(capture_file_sha256=hashlib.sha256(cap.read_bytes()).hexdigest(), book="DraftKings",
                                   source="dk_rendered_page", capture_date="2026-12-13", file_receipt_utc="2026-12-13T17:05:00Z")))
    a = argparse.Namespace(games=str(g), capture=str(cap), receipt=str(rec), out_local=str(tmp_path / "l.json"),
                           out_public=str(tmp_path / "p.json"))
    D.forward(a, clock=lambda: dt.datetime(2026, 12, 13, 17, 10, tzinfo=dt.timezone.utc))
    out = json.loads((tmp_path / "p.json").read_text())
    assert out["census"]["PRICED_SHADOW"] == 1 and "p_market" not in out["rows"][0]
    D.forward(a, clock=lambda: dt.datetime(2026, 12, 13, 18, 30, tzinfo=dt.timezone.utc))
    assert "PREDICTION_NOT_BEFORE_KICKOFF" in json.loads((tmp_path / "p.json").read_text())["rows"][0]["reasons"]
    monkeypatch.setattr(D, "TRAIN_FINGERPRINT", "f" * 64)
    with pytest.raises(SystemExit, match="TRAIN_FINGERPRINT_MISMATCH"):
        D.forward(a)
    rec.write_text(json.dumps({"capture_file_sha256": "0" * 64}))
    with pytest.raises(SystemExit, match="CAPTURE_SHA256_MISMATCH"):
        D.forward(a)


def test_capture_time_from_props_file_format():
    t = D.row_capture_utc({"capture_time_ct": "11:45 AM"}, "2026-12-13")
    assert t == dt.datetime(2026, 12, 13, 17, 45, tzinfo=dt.timezone.utc)
    assert D.row_capture_utc({"capture_utc": "2026-12-13T17:45:30Z", "capture_time_ct": "11:45 AM"}, "2026-12-13")
    with pytest.raises(ValueError, match="CONTRADICTORY"):
        D.row_capture_utc({"capture_utc": "2026-12-13T19:00:00Z", "capture_time_ct": "11:45 AM"}, "2026-12-13")
    with pytest.raises(ValueError):
        D.row_capture_utc({}, "2026-12-13")
