import json, sys, tempfile, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import endzone_dk_rows as E  # noqa: E402

START = "2026-12-26T21:30:00.000Z"


def p(name="A", cap="2026-12-26T10:05:52Z", book="draftkings", mk="player_reception_yds", o=-111, u=-113, line=50.5):
    return {"player_name": name, "market": mk, "bookmaker": book, "line": line, "over_odds": o, "under_odds": u,
            "captured_at": cap, "scheduled_start": START, "game_id": "2026_16_CIN_IND",
            "gsis_id": "00-" + name}  # one id per synthetic player (an id shared by two names is held)


class EndzoneRows(unittest.TestCase):
    def test_refuses_non_dk_late_one_sided_and_future_captures(self):
        rows, refused = E.endzone_rows([
            p("ok"), p("fd", book="fanduel"), p("late", cap=START), p("after", cap="2026-12-26T22:00:00Z"),
            p("oneside", u=None), p("future", cap="2026-12-26T21:00:00Z"), p("mk", mk="player_1st_td")],
            asof_utc="2026-12-26T20:30:00Z")
        self.assertEqual([r["player"] for r in rows], ["ok"])
        self.assertEqual(rows[0]["market"], "reception_yds")
        self.assertEqual(rows[0]["source"], "endzoneapi_draftkings")
        self.assertEqual(sorted(x["player"] for x in refused), ["after", "fd", "future", "late", "mk", "oneside"])

    def test_keeps_latest_pre_start_capture_per_player(self):
        rows, _ = E.endzone_rows([p(cap="2026-12-26T10:00:00Z", line=50.5), p(cap="2026-12-26T19:00:00Z", line=52.5)],
                                 asof_utc="2026-12-26T20:30:00Z")
        self.assertEqual([r["line"] for r in rows], [52.5])

    def test_owner_capture_wins_and_endzone_fills_gaps(self):
        ez, _ = E.endzone_rows([p("A", line=50.5), p("B", line=20.5)], asof_utc="2026-12-26T20:30:00Z")
        cap = [{"player": "A", "market": "reception_yds", "line": 49.5, "over": -115, "under": -105}]
        m = E.merge(cap, ez)
        self.assertEqual([(r["player"], r["line"], r["source"]) for r in m],
                         [("A", 49.5, "owner_capture"), ("B", 20.5, "endzoneapi_draftkings")])
        c = E.compare(cap, ez)
        self.assertEqual((c["matched"], c["differ"]), (1, 1))
        self.assertEqual(c["diffs"][0]["capture_vs_endzone"]["line"], (49.5, 50.5))

    def test_cli_output_feeds_card_props_input(self):
        d = Path(tempfile.mkdtemp())
        (d / "ez.json").write_text(json.dumps({"data": {"props": [p("A", o=110, u=-140)]}}))
        self.assertEqual(E.main(["--endzone", str(d / "ez.json"), "--asof-utc", "2026-12-26T20:30:00Z",
                                 "--out", str(d / "rows.json")]), 0)
        sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
        from research.experimental_card import card
        plays, refused = card.build(json.loads((d / "rows.json").read_text())["rows"])
        self.assertEqual(refused, [])
        self.assertEqual(len(card.build.eligible), 1)


def odds(cap="2026-12-26T12:05:47Z", sh=9.5, sa=-9.5):
    return {"data": {"game_id": "2026_16_CIN_IND", "home_team": "IND", "away_team": "CIN", "kickoff": START,
            "books": [{"bookmaker": "draftkings", "latest": {"ml_home": 341, "ml_away": -436, "spread_home": sh,
            "spread_home_odds": -112, "spread_away": sa, "spread_away_odds": -107, "total": 53.5,
            "total_over_odds": -115, "total_under_odds": -104, "captured_at": cap}}]}}


class EndzoneGames(unittest.TestCase):
    def test_game_row_matches_runner_board_and_refuses_bad_snapshots(self):
        rows, refused = E.endzone_game_rows([odds(), odds(cap=START), odds(sa=-8.5),
                                             {"data": {"away_team": "A", "home_team": "B", "books": []}}],
                                            asof_utc="2026-12-26T20:30:00Z")
        self.assertEqual(len(rows), 1)
        r = rows[0]
        self.assertEqual((r["book"], r["away"], r["home"], r["spread"], r["sp_a"], r["sp_h"], r["ml_a"], r["ml_h"]),
                         ("DK", "CIN", "IND", 9.5, -107, -112, -436, 341))
        self.assertEqual(len(refused), 3)

    def test_capture_game_wins(self):
        ez, _ = E.endzone_game_rows([odds()], asof_utc="2026-12-26T20:30:00Z")
        m = E.merge_games([{"book": "DK", "away": "CIN", "home": "IND", "spread": 9.0}], ez)
        self.assertEqual([(g["spread"], g["source"]) for g in m], [(9.0, "owner_capture")])

    def test_runner_accepts_endzone_game_row(self):
        sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "models" / "nfl"))
        import runit_nfl as R
        ez, _ = E.endzone_game_rows([odds()], asof_utc="2026-12-26T20:30:00Z")
        d = Path(tempfile.mkdtemp())
        (d / "b.json").write_text(json.dumps({"games": ez, "props": []}))
        (d / "p.json").write_text(json.dumps({"CIN@IND": {"away_pts": 30.0, "home_pts": 22.0, "source": "test",
                                                           "ratings_half_present": True}}))
        R.main(["--board", str(d / "b.json"), "--projections", str(d / "p.json"),
                "--asof-utc", "2026-12-26T20:30:00Z", "--out", str(d / "out")])
        self.assertTrue(any((d / "out").iterdir()))


if __name__ == "__main__":
    unittest.main()
