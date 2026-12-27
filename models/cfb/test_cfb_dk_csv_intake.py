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


class CaptureLabelsAndClocks(unittest.TestCase):
    """Shapes seen in the owner's Dec 2026 DK captures (synthetic prices)."""

    def test_long_market_labels_are_not_silently_dropped(self):
        rows = [row("Alpha @ Beta", "Spread", "-3.5", "-110", "-110"), row("Alpha @ Beta", "Total", "51.5", "-112", "-108"),
                row("Alpha @ Beta", "1st Half Spread", "-1.5", "-115", "-105"),
                row("Alpha @ Beta", "1st Half Total", "24.5", "-110", "-110"),
                row("Alpha @ Beta", "Alternate Spread", "-6.5", "+130", "-155"),
                row("Alpha @ Beta", "Alternate Total", "54.5", "+120", "-145")]
        lines, rep = C.convert(rows, GAMES, "2026-12-12")
        self.assertEqual(rep, [("Alpha @ Beta", "OK")])
        self.assertEqual((lines[0]["h1Spread"], lines[0]["h1Total"]), (-1.5, 24.5))
        self.assertEqual((lines[0]["altSpreads"], lines[0]["altTotals"]), ([[-6.5, 130, -155]], [[54.5, 120, -145]]))

    def test_unsupported_two_sided_markets_are_reported(self):
        lines, rep = C.convert(BASE + [row("Alpha @ Beta", "1Q Total", "10.5", "-110", "-110"),
                                       row("Alpha @ Beta", "Alt Team Total", "30.5", "+120", "-150", team="Beta")] * 2,
                               GAMES, "2026-12-12")
        self.assertEqual(len(lines), 1)
        self.assertIn(("Alpha @ Beta", "MARKET_NOT_CONVERTED 1Q Total x2"), rep)
        self.assertIn(("Alpha @ Beta", "MARKET_NOT_CONVERTED Alt Team Total x2"), rep)
        self.assertFalse([s for _, s in rep if "Anytime TD" in s])      # one-sided props stay out of scope

    def test_team_total_for_an_unknown_team_is_reported(self):
        _, rep = C.convert(BASE + [row("Alpha @ Beta", "Team Total", "20.5", "-110", "-110", team="BETA ST")], GAMES, "2026-12-12")
        self.assertIn(("Alpha @ Beta", "TEAM_TOTAL_TEAM_NOT_IN_GAME BETA ST"), rep)

    def test_24h_capture_clock(self):
        for t, kept in (("08:14", True), ("19:01:00", False), ("08:58 AM CT", True)):
            with self.subTest(t=t):
                lines, rep = C.convert([row("Alpha @ Beta", "Spread", "-3.5", "-110", "-110", t=t)], GAMES, "2026-12-19")
                self.assertEqual(bool(lines), kept, rep)

    def test_unreadable_capture_clock_is_a_named_refusal(self):
        for t in ("7:48", "", None, "noon"):       # "7:48" could be 7:48 PM: never guessed
            with self.subTest(t=t), self.assertRaisesRegex(C.IntakeError, "BAD_CAPTURE_TIME"):
                C.convert([row("Alpha @ Beta", "Spread", "-3.5", "-110", "-110", t=t)], GAMES, "2026-12-12")

    def test_lone_ladder_rung_labelled_as_a_main_market_is_not_a_main_line(self):
        rows = [row("Alpha @ Beta", "Spread", "-3.5", "-110", "-110"), row("Alpha @ Beta", "Total", "67.5", "+500", "-1000"),
                row("Alpha @ Beta", "Alt Total", "51.5", "-110", "-110")]
        lines, rep = C.convert(rows, GAMES, "2026-12-12")
        self.assertEqual(lines[0]["spread"], -3.5)
        self.assertNotIn("overUnder", lines[0])
        self.assertIn(("Alpha @ Beta", "MAIN_LINE_LOOKS_LIKE_ALT_RUNG Total 67.5"), rep)

class InputGuards(unittest.TestCase):
    """Adversarial intake findings, 2026-12-26 (synthetic rows)."""

    def test_spread_sign_contradicting_moneyline_withheld(self):
        rows = [row("Alpha @ Beta", "Spread", "+7.5", "-110", "-110"),
                row("Alpha @ Beta", "Moneyline", "", "-300", "+240"),
                row("Alpha @ Beta", "Alt Spread", "+10.5", "+250", "-330"),
                row("Alpha @ Beta", "Total", "51.5", "-110", "-110")]
        lines, rep = C.convert(rows, GAMES, "2026-12-12")
        L = lines[0]
        self.assertFalse({"spread", "spreadHomeOdds", "spreadAwayOdds", "altSpreads"} & set(L))
        self.assertEqual((L["homeMoneyline"], L["overUnder"]), (-300, 51.5))
        # break test round 3 CFB-1: the 1H Spread shares the suspect sign convention and is withheld too
        L = C.convert(rows + [row("Alpha @ Beta", "1H Spread", "+3.5", "-110", "-110")], GAMES, "2026-12-12")[0][0]
        self.assertFalse({"h1Spread", "h1HomeOdds", "h1AwayOdds"} & set(L))
        self.assertIn(("Alpha @ Beta", "SPREAD_SIGN_DISAGREES_ML Spread"), rep)

    def test_spread_sign_checked_after_flip_and_pickem_unchecked(self):
        rows = [row("Beta @ Alpha", "Spread", "3.5", "-105", "-115"), row("Beta @ Alpha", "Moneyline", "", "+145", "-170")]
        self.assertEqual(C.convert(rows, GAMES, "2026-12-12")[0][0]["spread"], -3.5)
        rows = [row("Alpha @ Beta", "Spread", "0", "-110", "-110"), row("Alpha @ Beta", "Moneyline", "", "+105", "-125")]
        self.assertEqual(C.convert(rows, GAMES, "2026-12-12")[0][0]["spread"], 0.0)

    def test_spread_sign_mismatch_on_most_games_refuses_file(self):
        games, rows = [], []
        for i in range(5):
            games.append({"id": 10 + i, "awayTeam": f"A{i}", "homeTeam": f"H{i}", "startDate": "2026-12-19T20:00:00Z"})
            rows += [row(f"A{i} @ H{i}", "Spread", "+6.5", "-110", "-110"), row(f"A{i} @ H{i}", "Moneyline", "", "-250", "+200")]
        with self.assertRaisesRegex(C.IntakeError, "SPREAD_SIGN_CONVENTION_MISMATCH"):
            C.convert(rows, games, "2026-12-12")

    def test_alt_spread_team_column_reads_named_side(self):
        away = BASE[:3] + [row("Alpha @ Beta", "Alt Spread", "+10.5", "-330", "+250", team="Alpha")]
        home = BASE[:3] + [row("Alpha @ Beta", "Alt Spread", "-10.5", "+250", "-330", team="Beta")]
        for rows in (away, home):
            self.assertEqual(C.convert(rows, GAMES, "2026-12-12")[0][0]["altSpreads"], [[-10.5, 250, -330]])
        # the same rung written for both sides is one quote, not a conflict
        lines, _ = C.convert(away + home[3:], GAMES, "2026-12-12")
        self.assertEqual(lines[0]["altSpreads"], [[-10.5, 250, -330]])
        lines, rep = C.convert(BASE[:3] + [row("Alpha @ Beta", "Alt Spread", "-10.5", "+250", "-330", team="Zeta")],
                               GAMES, "2026-12-12")
        self.assertNotIn("altSpreads", lines[0])
        self.assertTrue(any("ALT_LADDER_DROPPED Alt Spread" in s and "Zeta" in s for _, s in rep))

    def test_stale_capture_refused_against_asof(self):
        self.assertEqual(C.convert(BASE, GAMES, "2026-12-12", "2026-12-19T15:00:00Z"),
                         ([], [("Alpha @ Beta", "CAPTURE_STALE")]))
        # 36 h is the bound: 08:58 CT = 14:58Z; 36 h later is accepted, one minute more is not
        lines, rep = C.convert(BASE, [dict(GAMES[0], startDate="2026-12-21T20:00:00Z")], "2026-12-18",
                               "2026-12-20T02:58:00Z")
        self.assertEqual(rep, [("Alpha @ Beta", "OK")])
        lines, rep = C.convert(BASE, [dict(GAMES[0], startDate="2026-12-21T20:00:00Z")], "2026-12-18",
                               "2026-12-20T02:59:00Z")
        self.assertEqual(rep, [("Alpha @ Beta", "CAPTURE_STALE")])

    def test_nonpositive_totals_refused(self):
        for market, team in (("Total", ""), ("1H Total", ""), ("Team Total", "Beta")):
            for line in ("-51.5", "0", "-0"):
                with self.subTest(market=market, line=line), self.assertRaisesRegex(C.IntakeError, "NONPOSITIVE_TOTAL"):
                    C.convert([row("Alpha @ Beta", market, line, "-110", "-110", team=team)], GAMES, "2026-12-12")
        lines, rep = C.convert(BASE[:3] + [row("Alpha @ Beta", "Alt Total", "-40.5", "-110", "-110")], GAMES, "2026-12-12")
        self.assertNotIn("altTotals", lines[0])
        self.assertTrue(any("ALT_LADDER_DROPPED Alt Total" in s for _, s in rep))

    def test_unused_rows_are_reported(self):
        rows = [row("Alpha @ Beta", "Total", "51.5", "-110", ""),
                row("Alpha @ Beta", "Spread", "-3.5", "-110", "-110", team="Beta"),
                row("Alpha @ Beta", "Team Total", "27.5", "-110", "-110", team="Zeta"),
                row("Alpha @ Beta", "Spread ", "-3.5", "-110", "-110"),
                row("Alpha @ Beta", "Anytime TD", "", "+150", "", team="Alpha")]
        _, rep = C.convert(rows, GAMES, "2026-12-12")
        self.assertEqual(sorted(s for _, s in rep), ["MARKET_NOT_READ 'Spread '", "NO_PRICE", "ONE_SIDED Total",
                                                     "TEAM_ROW_NOT_READ Spread Beta", "TEAM_TOTAL_TEAM_NOT_IN_GAME Zeta"])

    def test_same_game_under_two_labels_refused(self):
        rows = BASE[:3] + [row("Beta @ Alpha", "Spread", "-6.5", "-110", "-110")]
        with self.assertRaisesRegex(C.IntakeError, "DUPLICATE_GAME_LABEL"):
            C.convert(rows, GAMES, "2026-12-12")

    def test_cli_ambiguous_time_exits_2(self):
        import csv
        games = [{"id": 3, "awayTeam": "Alpha", "homeTeam": "Beta", "startDate": "2026-11-01T18:00:00Z"}]
        with tempfile.TemporaryDirectory() as d:
            p, g, o = (os.path.join(d, n) for n in ("c.csv", "g.json", "i.json"))
            with open(p, "w", newline="") as f:
                w = csv.DictWriter(f, fieldnames=list(BASE[0])); w.writeheader()
                w.writerow(dict(BASE[0], capture_time_ct="01:30 AM"))
            json.dump(games, open(g, "w"))
            self.assertEqual(C.main([p, "--capture-date", "2026-11-01", "--season", "2026", "--cfbd-games", g,
                                     "--out", o]), 2)
            self.assertFalse(os.path.exists(o))


class ReviewDot866(unittest.TestCase):
    """Independent review of #866 (ChatGPT "Dot", 2026-12-27), synthetic rows only."""

    def test_unsupported_only_alias_does_not_abort_file(self):
        rows = BASE[:3] + [row("Beta @ Alpha", "Anytime TD", "", "+150", "", team="Alpha")]
        lines, rep = C.convert(rows, GAMES, "2026-12-12")
        self.assertEqual(lines[0]["spread"], -3.5)
        self.assertIn(("Beta @ Alpha", "NO_SUPPORTED_MARKET"), rep)   # attempted census stays visible
        # a supported row under the second label is still a genuine identity conflict
        with self.assertRaisesRegex(C.IntakeError, "DUPLICATE_GAME_LABEL"):
            C.convert(rows + [row("Beta @ Alpha", "Total", "51.5", "-112", "-108")], GAMES, "2026-12-12")

    def test_even_money_sign_forms_are_one_price(self):
        rows = [row("Alpha @ Beta", "Spread", "-1.5", "-110", "-110"),
                row("Alpha @ Beta", "Moneyline", "", "+100", "-100")]
        lines, rep = C.convert(rows, GAMES, "2026-12-12")
        self.assertEqual(lines[0]["spread"], -1.5)
        self.assertNotIn(("Alpha @ Beta", "SPREAD_SIGN_DISAGREES_ML Spread"), rep)
        lines, _ = C.convert(rows + [row("Alpha @ Beta", "Moneyline", "", "-100", "+100")], GAMES, "2026-12-12")
        self.assertEqual(len(lines), 1)

    def test_equivalent_line_spellings_are_one_quote(self):
        rows = BASE[:3] + [dict(BASE[0], line="-3.50"), dict(BASE[2], line="51.50")]
        self.assertEqual(C.convert(rows, GAMES, "2026-12-12")[0][0]["spread"], -3.5)
        rows = [row("Alpha @ Beta", "Spread", "3", "-110", "-110"), row("Alpha @ Beta", "Spread", "3.0", "-110", "-110"),
                row("Alpha @ Beta", "Moneyline", "", "+120", "-140")]
        self.assertEqual(C.convert(rows, GAMES, "2026-12-12")[0][0]["spread"], 3.0)

    def test_blank_spread_line_emits_no_price(self):
        rows = [row("Alpha @ Beta", "Spread", "", "-110", "-110"), row("Alpha @ Beta", "1H Spread", " ", "-110", "-110"),
                BASE[2]]
        lines, rep = C.convert(rows, GAMES, "2026-12-12")
        self.assertFalse({"spread", "spreadHomeOdds", "h1Spread", "h1HomeOdds"} & set(lines[0]))
        self.assertIn(("Alpha @ Beta", "NO_LINE Spread"), rep)
        self.assertIn(("Alpha @ Beta", "NO_LINE 1H Spread"), rep)

    def test_nonzero_moneyline_line_withheld(self):
        rows = [BASE[2], row("Alpha @ Beta", "Moneyline", "3.5", "-170", "+145")]
        lines, rep = C.convert(rows, GAMES, "2026-12-12")
        self.assertNotIn("homeMoneyline", lines[0])
        self.assertIn(("Alpha @ Beta", "MONEYLINE_LINE_NOT_EMPTY 3.5"), rep)
        for zero in ("", "0", "0.0"):
            lines, _ = C.convert([BASE[2], row("Alpha @ Beta", "Moneyline", zero, "-170", "+145")], GAMES, "2026-12-12")
            self.assertEqual(lines[0]["homeMoneyline"], -170)

    def test_near_half_decimal_lines_refused(self):
        for market, line in (("Spread", "-3.5000000000000001"), ("Total", "51.4999999999999999"),
                             ("Alt Spread", "-10.50000000000000001"), ("Spread", "1e1"), ("Total", "0x33")):
            with self.subTest(market=market, line=line):
                r = row("Alpha @ Beta", market, line, "-110", "-110")
                if market == "Alt Spread":
                    lines, rep = C.convert(BASE[:3] + [r], GAMES, "2026-12-12")
                    self.assertNotIn("altSpreads", lines[0])
                else:
                    with self.assertRaises(C.IntakeError):
                        C.convert([r], GAMES, "2026-12-12")

    def test_no_price_fixture_is_not_ok(self):
        for rows in ([row("Alpha @ Beta", "Total", "51.5", "-110", "")],
                     [row("Alpha @ Beta", "Spread", "-3.5", "-110", "-110", team="Beta")]):
            lines, rep = C.convert(rows, GAMES, "2026-12-12")
            self.assertEqual(lines, [])
            self.assertIn(("Alpha @ Beta", "NO_PRICE"), rep)
            self.assertNotIn(("Alpha @ Beta", "OK"), rep)

    def test_cli_strict_header(self):
        import csv
        for fields in ([k for k in BASE[0] if k != "under_price"], list(BASE[0]) + ["line"]):
            with self.subTest(fields=fields), tempfile.TemporaryDirectory() as d:
                p, g, o = (os.path.join(d, n) for n in ("c.csv", "g.json", "i.json"))
                with open(p, "w", newline="") as f:
                    w = csv.writer(f); w.writerow(fields); w.writerow([BASE[0].get(k, "") for k in fields])
                json.dump(GAMES, open(g, "w"))
                self.assertEqual(C.main([p, "--capture-date", "2026-12-12", "--season", "2026", "--cfbd-games", g,
                                         "--out", o]), 2)
                self.assertFalse(os.path.exists(o))


if __name__ == "__main__":
    unittest.main()
