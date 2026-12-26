"""DK capture CSV -> CFB RUN IT intake (PAPER / 0u). Synthetic rows only; not real prices."""
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import cfb_dk_csv_intake as C  # noqa: E402

GAMES = [{"id": 1, "awayTeam": "Alpha", "homeTeam": "Beta", "startDate": "2026-12-19T20:00:00.000Z"},
         {"id": 2, "awayTeam": "Gamma", "homeTeam": "Miami", "startDate": "2026-12-20T00:30:00.000Z"}]


def row(game, market, line="", over="", under="", team="", t="08:58 AM"):
    return {"player": "", "team": team, "game": game, "market": market, "line": line,
            "over_price": over, "under_price": under, "capture_time_ct": t}


BASE = [row("Alpha @ Beta", "Spread", "-3.5", "-110", "-110"),
        row("Alpha @ Beta", "Moneyline", "", "-170", "+145"),
        row("Alpha @ Beta", "Total", "51.5", "-112", "-108"),
        row("Alpha @ Beta", "1H Spread", "-1.5", "-115", "-105"),
        row("Alpha @ Beta", "1H Total", "24.5", "-110", "-110"),
        row("Alpha @ Beta", "Team Total", "27.5", "-115", "-115", team="Beta"),
        row("Alpha @ Beta", "Team Total", "23.5", "-120", "-110", team="Alpha"),
        row("Alpha @ Beta", "Alt Spread", "-10.5", "+250", "-330"),
        row("Alpha @ Beta", "Anytime TD", "", "+150", "", team="Alpha")]


class Convert(unittest.TestCase):
    def test_home_perspective_fields(self):
        lines, rep = C.convert(BASE, GAMES, "2026-12-12")
        L = lines[0]
        self.assertEqual(rep, [("Alpha @ Beta", "OK")])
        self.assertEqual((L["homeTeam"], L["spread"], L["spreadHomeOdds"], L["spreadAwayOdds"]), ("Beta", -3.5, -110, -110))
        self.assertEqual((L["homeMoneyline"], L["awayMoneyline"]), (-170, 145))
        self.assertEqual((L["overUnder"], L["h1Spread"], L["h1Total"]), (51.5, -1.5, 24.5))
        self.assertEqual((L["homeTT"], L["homeTTOver"], L["awayTT"], L["awayTTUnder"]), (27.5, -115, 23.5, -110))
        self.assertEqual(L["cfbd_game_id"], 1)

    def test_reversed_listing_flipped_with_prices(self):
        rows = [row("Beta @ Alpha", "Spread", "3.5", "-105", "-115"),
                row("Beta @ Alpha", "Moneyline", "", "+145", "-170"),
                row("Beta @ Alpha", "Team Total", "27.5", "-115", "-110", team="Beta")]
        lines, rep = C.convert(rows, GAMES, "2026-12-12")
        L = lines[0]
        self.assertEqual(rep, [("Beta @ Alpha", "FLIPPED_TO_CFBD")])
        self.assertEqual((L["awayTeam"], L["homeTeam"]), ("Alpha", "Beta"))
        self.assertEqual((L["spread"], L["spreadHomeOdds"], L["spreadAwayOdds"]), (-3.5, -115, -105))
        self.assertEqual((L["homeMoneyline"], L["awayMoneyline"]), (-170, 145))
        self.assertEqual((L["homeTT"], L["homeTTUnder"]), (27.5, -110))

    def test_dk_name_alias_and_missing_game(self):
        rows = [row("Gamma @ Miami FL", "Total", "60.5", "-110", "-110"), row("Nope @ Never", "Total", "40.5", "-110", "-110")]
        lines, rep = C.convert(rows, GAMES, "2026-12-12")
        self.assertEqual([l["homeTeam"] for l in lines], ["Miami"])
        self.assertIn(("Nope @ Never", "NO_CFBD_GAME"), rep)

    def test_conflicting_duplicate_refused(self):
        with self.assertRaises(C.IntakeError):
            C.convert(BASE + [row("Alpha @ Beta", "Spread", "-4", "-110", "-110")], GAMES, "2026-12-12")

    def test_identical_duplicate_allowed(self):
        lines, _ = C.convert(BASE + [BASE[0]], GAMES, "2026-12-12")
        self.assertEqual(len(lines), 1)

    def test_capture_after_kickoff_drops_game(self):
        late = [row("Alpha @ Beta", "Spread", "-3.5", "-110", "-110", t="02:30 PM")]   # 20:30Z > 20:00Z
        lines, rep = C.convert(late, GAMES, "2026-12-19")
        self.assertEqual((lines, rep), ([], [("Alpha @ Beta", "CAPTURED_AFTER_KICKOFF")]))

    def test_bad_price_refused(self):
        with self.assertRaises(C.IntakeError):
            C.convert([row("Alpha @ Beta", "Total", "51.5", "abc", "-110")], GAMES, "2026-12-12")

    def test_cli_offline_writes_private_file(self):
        import csv
        with tempfile.TemporaryDirectory() as d:
            p, g, o = (os.path.join(d, n) for n in ("c.csv", "g.json", "i.json"))
            with open(p, "w", newline="") as f:
                w = csv.DictWriter(f, fieldnames=list(BASE[0])); w.writeheader(); w.writerows(BASE)
            json.dump(GAMES, open(g, "w"))
            r = subprocess.run([sys.executable, os.path.join(HERE, "cfb_dk_csv_intake.py"), p, "--capture-date",
                                "2026-12-12", "--season", "2026", "--cfbd-games", g, "--out", o],
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(oct(os.stat(o).st_mode & 0o777), "0o600")
            doc = json.load(open(o))
            self.assertEqual(len(doc["lines"]), 1)
            self.assertEqual(len(doc["source_csv_sha256"]), 64)




class BowlSafety(unittest.TestCase):
    def test_bad_main_lines(self):
        for line in ("NaN", "inf", "51.25"):
            with self.assertRaises(C.IntakeError):
                C.convert([dict(BASE[2], line=line)], GAMES, "2026-12-19")

    def test_price_floor(self):
        with self.assertRaises(C.IntakeError):
            C.convert([dict(BASE[0], over_price="-99")], GAMES, "2026-12-19")

    def test_repeat_matchup(self):
        for game in (dict(GAMES[0],id=3), dict(GAMES[0],id=4,homeTeam="Alpha",awayTeam="Beta")):
            self.assertEqual(C.convert(BASE,GAMES+[game],"2026-12-19")[0], [])

    def test_preserve_latest_capture(self):
        rows = [BASE[0], dict(BASE[2],capture_time_ct="09:01 AM")]
        lines, _ = C.convert(rows,GAMES,"2026-12-19","2026-12-19T15:02:00Z")
        self.assertEqual(lines[0]["captured_at"],"2026-12-19T15:01:00+00:00")

    def test_pregame_cutoff(self):
        for cutoff in ("2026-12-19T14:57:59Z","2026-12-19T20:00:00Z"):
            self.assertFalse(C.convert(BASE,GAMES,"2026-12-19",cutoff)[0])
        self.assertTrue(C.convert(BASE,GAMES,"2026-12-19","2026-12-19T14:58:00Z")[0])


if __name__ == "__main__":
    unittest.main()
