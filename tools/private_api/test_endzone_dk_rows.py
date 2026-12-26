import json, sys, tempfile, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import endzone_dk_rows as E  # noqa: E402

START = "2026-12-26T21:30:00.000Z"


def p(name="A", cap="2026-12-26T10:05:52Z", book="draftkings", mk="player_reception_yds", o=-111, u=-113, line=50.5):
    return {"player_name": name, "market": mk, "bookmaker": book, "line": line, "over_odds": o, "under_odds": u,
            "captured_at": cap, "scheduled_start": START, "game_id": "2026_16_CIN_IND", "gsis_id": "00-1"}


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


if __name__ == "__main__":
    unittest.main()
