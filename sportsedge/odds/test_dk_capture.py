"""Unit tests for the DK capture adapter/census. Synthetic rows plus the #57-posted Dec 2 close file."""
import hashlib
import os
import tempfile
import unittest
from pathlib import Path

from sportsedge.odds import dk_capture as C

HDR = "player,team,game,market,line,over_price,under_price,capture_time_ct\n"
# Original DK quote files are not committed (public repo, CLAUDE.md section 6). The Dec 2 close capture is the CSV
# posted in #57 c7362503330 (Drive 1iXJM7BxOikFhABtTZZliKiJKtBH82UJi); point SPORTSEDGE_DEC2_CLOSE_CSV at a local copy.
DEC2_SHA256 = "0633d5ff62c0e1b1a31ed25c8e4c4dfcb30c2efa7df0daad9afd5f0a3c92a393"
DEC2 = Path(os.environ.get("SPORTSEDGE_DEC2_CLOSE_CSV", "/nonexistent"))


def write(body):
    f = tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False)
    f.write(HDR + body); f.close()
    return f.name


GOOD = (",,Ball State @ Akron,Spread,-12.5,-118,-103,9:14 AM\n"
        ",,Ball State @ Akron,Moneyline,,-900,+600,9:14 AM\n"
        ",,Ball State @ Akron,Total,138.5,-113,-107,9:14 AM\n"
        ",Ball State,Ball State @ Akron,Team Total,62.5,-125,-105,9:14 AM\n"
        ",Akron,Ball State @ Akron,Team Total,75.5,-120,-110,9:14 AM\n")


class Adapter(unittest.TestCase):
    def test_every_seen_spelling_is_canonical_and_unknown_is_kept(self):
        for a, b in (("Alt Spread", "Alternate Spread"), ("Pts+Reb", "Pts + Reb"), ("3-Pointers Made", "Threes"),
                     ("Pts+Reb+Ast", "Pts + Reb + Ast")):
            self.assertEqual(C.canonical(a), C.canonical(b))
        rows, bad, _ = C.parse(write(",,A @ B,Double Result,,+100,,1 PM\n"))
        self.assertEqual(rows[0]["family"], "UNKNOWN_MARKET_LABEL")

    def test_header_enforced(self):
        p = tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False); p.write("a,b\n1,2\n"); p.close()
        with self.assertRaisesRegex(ValueError, "CAPTURE_HEADER_INVALID"):
            C.parse(p.name)

    def test_arbiter_home_perspective_ok_and_flipped_caught(self):
        rows, _, _ = C.parse(write(GOOD))
        self.assertEqual(C.arbiter(rows), "PERSPECTIVE_OK")
        flipped = GOOD.replace("Spread,-12.5,-118,-103", "Spread,+12.5,-112,-108")
        rows, _, _ = C.parse(write(flipped))
        self.assertEqual(C.arbiter(rows), "PERSPECTIVE_SUSPECT")

    def test_nfl_abbreviation_team_totals_pair(self):
        body = (",,KC Chiefs @ LA Rams,Spread,+2.5,-113,-106,9 AM\n,,KC Chiefs @ LA Rams,Total,43.5,-110,-110,9 AM\n"
                ",KC,KC Chiefs @ LA Rams,Team Total,22.5,-120,-105,9 AM\n,LA,KC Chiefs @ LA Rams,Team Total,20.5,-120,-110,9 AM\n")
        rows, _, _ = C.parse(write(body))
        self.assertEqual(C.arbiter(rows), "PERSPECTIVE_OK")

    def test_suspect_game_sided_rows_quarantined_totals_kept(self):
        flipped = GOOD.replace("Spread,-12.5,-118,-103", "Spread,+12.5,-112,-108")
        rows, _, _ = C.normalize(write(flipped))
        use = {r["family"]: r["usable"] for r in rows if not r["team"]}
        self.assertEqual(use, {"SPREAD": False, "ML": False, "TOTAL": True})
        rows, _, _ = C.normalize(write(GOOD))
        self.assertTrue(all(r["usable"] for r in rows))

    def test_market_implied_inversion(self):
        rows, _, _ = C.parse(write(GOOD))
        m = C.market_implied(rows)
        self.assertEqual(m["implied"], dict(margin_home=12.5, total=138.5, team_total_home=75.5, team_total_away=63.0))
        self.assertAlmostEqual(m["ML"]["p_home_or_over"] + m["ML"]["p_away_or_under"], 1.0, places=6)
        self.assertGreater(m["ML"]["p_home_or_over"], 0.85)

    def test_exclusions_flagged_not_dropped(self):
        rows, _, _ = C.parse(write(",,Illinois @ Tennessee Tech,Total,150.5,-110,-110,1 PM\n"
                                   ",,Bulls @ Bears,Total,40.5,-110,-110,1 PM\n"))
        self.assertEqual([r["excluded_at_card_time"] for r in rows], [True, False])

    def test_golf_event_rows_parse(self):
        rows, bad, _ = C.parse(write("Scottie Scheffler,,Hero World Challenge 2026,Outright,,+215,,6 PM\n"))
        self.assertEqual((rows[0]["family"], bad), ("GOLF_OUTRIGHT", {}))

    @unittest.skipUnless(DEC2.is_file(), "SPORTSEDGE_DEC2_CLOSE_CSV not set (original quote file is not committed)")
    def test_real_dec2_close_capture_flags_away_perspective_games(self):
        self.assertEqual(hashlib.sha256(DEC2.read_bytes()).hexdigest(), DEC2_SHA256)
        cen = C.census([str(DEC2)], "CBB")
        self.assertEqual(cen["files"][0]["rows"], 408)
        self.assertEqual(cen["perspective_check"]["PERSPECTIVE_SUSPECT"], 40)
        self.assertEqual(cen["unknown_labels"], {})
        fams = {m["family"]: m for m in cen["coverage"]}
        self.assertEqual(fams["1H_SPREAD"]["status"], "NO_MODEL")
        self.assertEqual(fams["SPREAD"]["posted_rows"], 51)


if __name__ == "__main__":
    unittest.main()
