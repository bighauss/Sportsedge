"""P2S-1 intake (TEST_PLAN.md): Muse's two-sided capture file -> frozen-runner board props + paired rows. PAPER/0u."""
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1] / "models" / "nfl"))
import p2s_intake as I          # noqa: E402
import runit_ledger as L        # noqa: E402

HEAD = "player,team,game,market,line,over_price,under_price,capture_time_ct,book\n"
KICK = {"PIT@JAX": "2026-12-14T01:15:00Z"}          # Dec 13 7:15 PM CT


def csv(*rows, head=HEAD):
    return (head + "".join(",".join(r) + "\n" for r in rows)).encode()


def row(player="Jaylen Warren", market="Rushing Yards", line="54.5", o="-115", u="-105",
        t="2026-12-13 10:05", book="DK", game="PIT @ JAX", team="PIT"):
    return (player, team, game, market, line, o, u, t, book)


class Intake(unittest.TestCase):
    def go(self, *rows, **kw):
        return I.intake(csv(*rows, **kw), KICK)

    def test_good_row_maps_to_frozen_rung_and_paired_no_vig(self):
        out = self.go(row())
        self.assertEqual(out["rejected"], [])
        self.assertEqual(out["board_props"], [{"book": "DK", "file": "8.03.40", "game": ["PIT", "JAX"],
                                               "player": "Jaylen Warren", "line": 55, "odds": -115}])
        p = out["paired"][0]
        self.assertAlmostEqual(p["pm_2sided"], L.nv(-115, -105)[0])
        self.assertAlmostEqual(p["pm_1sided"], min(.97, L.imp(-115) / L.ONE_SIDED_VIG))
        self.assertEqual(p["capture_utc"], "2026-12-13T16:05:00Z")

    def test_header_must_be_exact(self):
        with self.assertRaises(I.Blocked):
            I.intake(csv(row()[:-1], head=HEAD.replace(",book", "")), KICK)

    def test_rejections_are_named(self):
        out = self.go(row(book="DraftKings"), row(o="abc"), row(o="+150", u="+150"),
                      row(t="2026-12-13 19:20"), row(game="NE @ BUF"), row(line="54"))
        self.assertEqual([r for _, r in out["rejected"]],
                         ["BOOK_NOT_DK", "INVALID_PRICE", "QUOTE_INSANE", "POST_KICKOFF",
                          "GAME_NOT_ON_SLATE", "LINE_NOT_HALF_POINT"])
        self.assertEqual(out["board_props"], [])

    def test_conflicting_duplicates_both_out_identical_kept_once(self):
        out = self.go(row(), row(o="-120", u="+100"), row(player="Najee Harris"), row(player="Najee Harris"))
        self.assertEqual(sorted(r for _, r in out["rejected"]),
                         ["CONFLICTING_DUPLICATE", "CONFLICTING_DUPLICATE", "DUPLICATE_IDENTICAL"])
        self.assertEqual([p["player"] for p in out["board_props"]], ["Najee Harris"])

    def test_unmodelled_families_are_named_gaps(self):
        out = self.go(row(market="Passing Attempts", line="30.5"), row(market="Anytime TD", line="0.5"),
                      row(market="Longest Rush", line="12.5"))
        self.assertEqual(out["no_model"], {"Passing Attempts": 1, "Anytime TD": 1})
        self.assertEqual([r for _, r in out["rejected"]], ["NO_MODEL:Passing Attempts", "NO_MODEL:Anytime TD",
                                                           "UNKNOWN_MARKET:Longest Rush"])

    def test_pass_tds_rung(self):
        out = self.go(row(player="Aaron Rodgers", market="Passing Touchdowns", line="1.5", o="+120", u="-150"))
        self.assertEqual(out["board_props"][0]["line"], 2)

    def test_window_is_last_capture_strictly_before_kickoff(self):
        out = self.go(row(t="2026-12-13 10:05"), row(t="2026-12-13 17:50", o="-120", u="+100"),
                      row(t="2026-12-13 19:15"))
        w = I.scoring_window(out["paired"], KICK)
        self.assertEqual([p["capture_utc"] for p in w], ["2026-12-13T23:50:00Z"])
        self.assertIn("POST_KICKOFF", [r for _, r in out["rejected"]])


class ChallengerRow(unittest.TestCase):
    X = {"book": "DK", "file": "8.03.40", "game": ["PIT", "JAX"], "player": "J W", "line": 55, "odds": -115}

    def test_one_sided_anchor_reproduces_the_frozen_row_exactly(self):
        frozen = L.prop_row(self.X, "PIT@JAX", (20.0, 23.0), 42.5)
        same = I.p2s_prop_row(self.X, "PIT@JAX", (20.0, 23.0), 42.5, min(.97, L.imp(-115) / L.ONE_SIDED_VIG))
        self.assertEqual({k: v for k, v in same.items() if k != "vig_basis"},
                         {k: v for k, v in frozen.items() if k != "vig_basis"})
        self.assertEqual(same["vig_basis"], "P2S1_two_sided_no_vig")

    def test_two_sided_anchor_moves_only_through_pm(self):
        a = I.p2s_prop_row(self.X, "PIT@JAX", (20.0, 23.0), 42.5, 0.50)
        b = I.p2s_prop_row(self.X, "PIT@JAX", (20.0, 23.0), 42.5, 0.55)
        self.assertNotEqual(a["model_p"], b["model_p"])
        self.assertEqual((a["market_p"], b["market_p"]), (0.50, 0.55))


if __name__ == "__main__":
    unittest.main()
