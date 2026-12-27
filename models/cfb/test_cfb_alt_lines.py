"""CFB alternate spreads and totals: intake -> pricing -> runner -> grading. PAPER / 0u.

Synthetic teams and synthetic odds only (the repo is public; real DK captures stay private).
"""
import copy
import datetime as dt
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import cfb_alt_lines as ALT  # noqa: E402
import cfb_dk_csv_intake as C  # noqa: E402
import cfb_run_it as R  # noqa: E402
import cfb_run_it_grade as G  # noqa: E402
import cfb_run_it_picks as P  # noqa: E402
import sportsedge_cfb_model as M  # noqa: E402
import test_cfb_run_it as TR  # noqa: E402  existing synthetic fixture
from test_cfb_dk_csv_intake import GAMES, row  # noqa: E402

NOW = "2026-11-21T17:00:00+00:00"
# UCLA @ Michigan in the fixture: model margin about -2.3 (Michigan home), total about 55.1.
MAIN = dict(TR.INTAKE["lines"][0])
ALT_SPREADS = [[-6.5, 260, -340], [-0.5, 125, -150], [7.5, -260, 210], [10.0, -320, 245], [14.5, -700, 480]]
ALT_TOTALS = [[30.5, -260, 210], [40.5, 160, -195], [44.0, 230, -290]]


def run(lines):
    fx = TR.fixture()
    intake = {"captured": "fixture", "injuries": [], "lines": lines, "props": []}
    return R.run(intake, copy.deepcopy(fx), dt.datetime.fromisoformat(NOW), lambda *_: fx["_weather"])


def proj(margin=-2.3, total=55.1):
    return {"home": "Michigan", "away": "UCLA", "game": {"id": 7}, "margin": margin, "total": total}


class Intake(unittest.TestCase):
    def rows(self):
        return [row("Alpha @ Beta", "Spread", "-3.5", "-110", "-110"),
                row("Alpha @ Beta", "Total", "51.5", "-112", "-108"),
                row("Alpha @ Beta", "Alt Spread", "-10.5", "+250", "-330"),
                row("Alpha @ Beta", "Alt Spread", "\u22127.5", "+150", "-180"),
                row("Alpha @ Beta", "Alt Spread", "3.5", "-210", "+175"),
                row("Alpha @ Beta", "Alt Spread", "6.5", "-300", ""),          # one-sided: left out
                row("Alpha @ Beta", "Alt Total", "44.5", "-220", "+180"),
                row("Alpha @ Beta", "Alt Total", "58.5", "+190", "-235"),
                row("Alpha @ Beta", "Alt Team Total", "30.5", "+150", "-180", team="Beta")]

    def test_ladders_are_kept_per_line_with_exact_prices(self):
        lines, rep = C.convert(self.rows(), GAMES, "2026-12-12")
        L = lines[0]
        self.assertEqual(rep, [("Alpha @ Beta", "OK"), ("Alpha @ Beta", "MARKET_NOT_CONVERTED Alt Team Total x1")])
        self.assertEqual(L["altSpreads"], [[-10.5, 250, -330], [-7.5, 150, -180], [3.5, -210, 175]])
        self.assertEqual(L["altTotals"], [[44.5, -220, 180], [58.5, 190, -235]])
        self.assertNotIn("altTeamTotals", L)
        self.assertEqual((L["spread"], L["overUnder"]), (-3.5, 51.5))

    def test_main_fields_unchanged_by_alts(self):
        with_alts, _ = C.convert(self.rows(), GAMES, "2026-12-12")
        without, _ = C.convert([r for r in self.rows() if not r["market"].startswith("Alt")], GAMES, "2026-12-12")
        a = {k: v for k, v in with_alts[0].items() if k not in ("altSpreads", "altTotals")}
        self.assertEqual(a, without[0])

    def test_flipped_game_negates_alt_spreads_and_swaps_prices(self):
        rows = [dict(r, game="Beta @ Alpha") for r in self.rows()]
        lines, rep = C.convert(rows, GAMES, "2026-12-12")
        L = lines[0]
        self.assertEqual(rep, [("Beta @ Alpha", "FLIPPED_TO_CFBD"), ("Beta @ Alpha", "MARKET_NOT_CONVERTED Alt Team Total x1")])
        self.assertEqual(L["altSpreads"], [[-3.5, 175, -210], [7.5, -180, 150], [10.5, -330, 250]])
        self.assertEqual(L["altTotals"], [[44.5, -220, 180], [58.5, 190, -235]])

    def test_conflicting_rung_drops_that_ladder_and_repeats_collapse(self):
        rows = self.rows() + [row("Alpha @ Beta", "Alt Spread", "-10.5", "+250", "-330")]
        self.assertEqual(C.convert(rows, GAMES, "2026-12-12")[0][0]["altSpreads"][0], [-10.5, 250, -330])
        rows.append(row("Alpha @ Beta", "Alt Spread", "-10.5", "+260", "-340"))
        lines, rep = C.convert(rows, GAMES, "2026-12-12")
        self.assertNotIn("altSpreads", lines[0])
        self.assertIn("altTotals", lines[0])
        self.assertIn(("Alpha @ Beta", "ALT_LADDER_DROPPED Alt Spread CONFLICTING_DUPLICATE:-10.5"), rep)

    def test_bad_alt_cell_never_costs_the_main_lines(self):
        clean, _ = C.convert([r for r in self.rows() if not r["market"].startswith("Alt")], GAMES, "2026-12-12")
        for line, over in (("44.25", "-110"), ("", "-110"), ("PK", "-110"), ("44.5", "EVEN")):
            with self.subTest(line=line, over=over):
                bad = row("Alpha @ Beta", "Alt Total", line, over, "-110")
                lines, rep = C.convert(self.rows() + [bad], GAMES, "2026-12-12")
                self.assertNotIn("altTotals", lines[0])
                self.assertEqual({k: v for k, v in lines[0].items() if k != "altSpreads"}, clean[0])
                self.assertEqual(sum("ALT_LADDER_DROPPED Alt Total" in st for _, st in rep), 1)
        for when in ("", "8.58", None):
            with self.subTest(capture_time=when):
                bad = dict(row("Alpha @ Beta", "Alt Total", "44.5", "-220", "+180"), capture_time_ct=when)
                lines, rep = C.convert(self.rows() + [bad], GAMES, "2026-12-12")
                self.assertEqual({k: v for k, v in lines[0].items() if k != "altSpreads"}, clean[0])
                self.assertIn(("Alpha @ Beta", "ALT_LADDER_DROPPED Alt Total BAD_CAPTURE_TIME"), rep)
        with self.assertRaises(C.IntakeError):      # a bad main price still refuses the capture
            C.convert([row("Alpha @ Beta", "Total", "51.5", "EVEN", "-110")], GAMES, "2026-12-12")


class Pricing(unittest.TestCase):
    def line(self, **kw):
        L = dict(MAIN, altSpreads=ALT_SPREADS, altTotals=ALT_TOTALS); L.update(kw); return L

    def test_rows_reuse_the_frozen_distribution(self):
        rows, refused = ALT.price_alts(proj(), self.line(), R.quote_sanity)
        by = {(r["market"], r["pick"]): r for r in rows}
        r = by[("Alt Spread", "Michigan -0.5")]
        self.assertAlmostEqual(r["p_model"], M.pgt(-2.3, 0.5, M.SD_MARGIN), places=12)
        self.assertEqual(r["odds"], 125)
        self.assertEqual(r["signal"], "7|SIDE|Michigan")
        o = by[("Alt Total", "Over 40.5")]
        self.assertAlmostEqual(o["p_model"], M.pgt(55.1, 40.5, M.SD_TOTAL), places=12)
        self.assertEqual((o["direction"], o["signal"], o["odds"]), ("over", "7|PTS|UP", 160))
        # a whole-point rung carries its push
        self.assertGreater(by[("Alt Spread", "Michigan +10")]["p_push"], 0)
        # +260 and +480 break the owner +250 cap; the rest of the ladder is still priced
        capped = [w for w in refused if "OWNER_MAX_PRICE" in w]
        self.assertEqual(len(capped), 2, refused)
        self.assertIn(("Alt Spread", "UCLA +0.5"), by)

    def test_side_probabilities_sum_with_push(self):
        rows, _ = ALT.price_alts(proj(), self.line(), R.quote_sanity)
        pairs = {}
        for r in rows:
            pairs.setdefault((r["market"], abs(r["line"])), []).append(r)
        for rs in pairs.values():
            self.assertEqual(len(rs), 2)
            self.assertAlmostEqual(rs[0]["p_model"] + rs[1]["p_model"] + rs[0]["p_push"], 1.0, places=12)

    def test_no_main_line_no_alt_pricing(self):
        L = self.line(spreadHomeOdds=None)
        rows, refused = ALT.price_alts(proj(), L, R.quote_sanity)
        self.assertFalse([r for r in rows if r["market"] == "Alt Spread"])
        self.assertTrue(any("ALT_NO_MAIN_LINE" in w for w in refused))

    def test_rung_that_fails_quote_sanity_is_withheld(self):
        L = self.line(altTotals=[[40.5, 160, -195], [34.5, -400, -400]])
        rows, refused = ALT.price_alts(proj(), L, R.quote_sanity)
        self.assertTrue(any("34.5" in w and "NOVIG_SUM_OUT_OF_RANGE" in w for w in refused), refused)
        self.assertTrue([r for r in rows if r["pick"] == "Over 40.5"])


class Runner(unittest.TestCase):
    def test_no_alts_leaves_the_card_unchanged(self):
        # only the input hash may differ: it hashes the line record, empty ladders included
        def strip(card):
            return [{k: v for k, v in r.items() if k != "input_sha256"} for r in card]
        base = run([dict(MAIN)])
        empty = run([dict(MAIN, altSpreads=[], altTotals=[])])
        self.assertTrue(base[0])
        self.assertEqual(strip(base[0]), strip(empty[0]))

    def test_alts_flow_through_the_unchanged_card_rules(self):
        card, projs, withheld, _ = run([dict(MAIN, altSpreads=ALT_SPREADS, altTotals=ALT_TOTALS)])
        alt = [r for r in card if r["market"].startswith("Alt")]
        self.assertTrue(alt, card)
        # one play per (game, correlation signal): an alt never stacks on its main line or another rung
        sig = [(r["gameId"], r["signal"]) for r in card]
        self.assertEqual(len(sig), len(set(sig)))
        self.assertLessEqual(len(card), R.MAX_PLAYS_PER_GAME)
        for r in card:
            self.assertGreater(r["ev_blend"], 0)
            self.assertFalse(M.contradicts(r))
            self.assertLessEqual(r["odds"], 250)
            self.assertIn("input_sha256", r)
        self.assertTrue(any("OWNER_MAX_PRICE" in w for _, w in withheld))

    def test_opposite_rungs_are_never_both_ranked(self):
        # Opposite sides carry different signals, so STACK_CAP_CLUSTER alone let both through.
        cases = [dict(MAIN, spread=2.5, altSpreads=[[-9.5, 170, -205], [12.5, -205, 170]]),
                 dict(MAIN, overUnder=55.5, altTotals=[[45.5, -150, 125], [65.5, 125, -150]])]
        for line in cases:
            card, _, withheld, _ = run([line])
            for fam in ("SIDE", "PTS"):
                rows = [r for r in card if r["signal"].split("|")[1] == fam]
                if any(R.is_alt(r) for r in rows):
                    self.assertEqual(len(rows), 1, rows)
        up, down, other = ({"gameId": 7, "game": "g", "market": m, "pick": p, "signal": s} for m, p, s in
                           (("Alt Total", "Over 45.5", "7|PTS|UP"), ("Total", "Under 55.5", "7|PTS|DOWN"),
                            ("Spread", "Michigan +2.5", "7|SIDE|Michigan")))
        kept, refused = R.lane_caps([dict(up), dict(down), dict(other)])
        self.assertEqual([r["pick"] for r in kept], ["Over 45.5", "Michigan +2.5"])
        self.assertIn("STACK_CAP_ALT", refused[0][1])
        kept, _ = R.lane_caps([dict(up, market="Total"), dict(down)])    # no alt: rule on main unchanged
        self.assertEqual(len(kept), 2)

    def test_dropped_decimal_is_refused_by_name(self):
        card, _, withheld, _ = run([dict(MAIN, altSpreads=[[-105.0, 240, -300]], altTotals=[[455.0, 240, -300]])])
        self.assertFalse([r for r in card if R.is_alt(r)])
        self.assertEqual(sum("ALT_OFF_MAIN_LINE" in w for _, w in withheld), 2, withheld)

    def test_bowl_alt_over_is_withheld_as_bias_suspect(self):
        fx = TR.fixture()
        for g in fx["games"][:1]:
            g.update(seasonType="postseason", week=16, neutralSite=True)
        intake = {"captured": "fixture", "injuries": [], "props": [],
                  "lines": [dict(MAIN, altSpreads=[], altTotals=[[40.5, 160, -195]])]}
        card, _, withheld, _ = R.run(intake, fx, dt.datetime.fromisoformat(NOW), lambda *_: fx["_weather"])
        self.assertFalse([r for r in card if r["market"] == "Alt Total" and r["direction"] == "over"])
        self.assertTrue(any("Alt Total Over 40.5" in w and "BIAS_SUSPECT_431" in w for _, w in withheld), withheld)

    def test_identical_inputs_identical_alt_rows(self):
        lines = [dict(MAIN, altSpreads=ALT_SPREADS, altTotals=ALT_TOTALS)]
        self.assertEqual(run(lines)[0], run(copy.deepcopy(lines))[0])


class Settlement(unittest.TestCase):
    G = {"homeTeam": "Michigan", "awayTeam": "UCLA", "homePoints": 24, "awayPoints": 14, "completed": True}

    def test_alt_spread_and_total_grade_with_pushes(self):
        cases = [({"market": "Alt Spread", "pick": "Michigan -10"}, "P"),
                 ({"market": "Alt Spread", "pick": "Michigan -9.5"}, "W"),
                 ({"market": "Alt Spread", "pick": "UCLA +10.5"}, "W"),
                 ({"market": "Alt Spread", "pick": "UCLA +9.5"}, "L"),
                 ({"market": "Alt Total", "pick": "Over 38", "line": 38.0}, "P"),
                 ({"market": "Alt Total", "pick": "Under 40.5", "line": 40.5}, "W")]
        for r, want in cases:
            self.assertEqual(G.result(r, self.G, {})[0], want, r)

    def test_picks_adapter_keeps_alts_apart_from_mains(self):
        base = {"game": "UCLA @ Michigan", "odds": 125, "p_model": 0.4}
        self.assertEqual(P.convert_row(dict(base, market="Alt Spread", pick="Michigan -0.5"))["bet_type"], "ALT_SPREAD")
        self.assertEqual(P.convert_row(dict(base, market="Alt Total", pick="Over 40.5"))["bet_type"], "ALT_TOTAL")


if __name__ == "__main__":
    unittest.main()
