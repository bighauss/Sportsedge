"""A whole board signed from the away side, and a first half signed the other way (SYNTHETIC; PAPER / 0u).

The per-game guard (test_cbb_side_orientation_guard.py) needs DK's team totals or a moneyline that contradicts
the spread. On the real Dec 2 capture both spread and moneyline were away-signed: 40 games with team totals were
caught and 11 were still priced. A reversed board with no team totals at all passed whole.
"""
import sys, tempfile, unittest
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parents[1]))
import cbb_run_it as R
import cbbd_paper_synthetic as S
import test_cbb_run_it as T
from test_cbb_screenshot_bindings import game, row

NET = sorted(range(7, 41), key=lambda i: (i * 37 % 30 - i * 53 % 30, i))          # the fixture ratings, worst team first
PAIRS = [(NET[k], NET[k + 13]) if k % 2 else (NET[k + 13], NET[k]) for k in range(13)]


def slate(n):
    """provider games and ESPN events with n more home games."""
    games, boxes = T.provider(); espn = T.espn()
    for h, a in PAIRS[:n]:
        games.append({"id": 9100 + h, "season": S.SEASON, "startDate": S.TIP, "startTimeTbd": False, "status": "scheduled",
                      "homeTeamId": h, "awayTeamId": a, "homeTeam": f"Synthetic {h}", "awayTeam": f"Synthetic {a}", "neutralSite": False})
        espn["events"].append({"competitions": [{"date": S.TIP, "neutralSite": False, "competitors": [
            {"homeAway": "home", "team": {"location": f"Synthetic {h}"}}, {"homeAway": "away", "team": {"location": f"Synthetic {a}"}}]}]})
    return dict(games=games, boxes=boxes, espn=espn)


def build(board, n):
    with tempfile.TemporaryDirectory() as d:
        return T.run(d, board_rows=board, totals_order_verified=True, **slate(n))


def lines(n):
    """{(away, home): the model's own home line, half-point grid} for games with a line of 5 or more."""
    card, names, _ = build([], n)
    out = {}
    for r in card["rows"]:
        if r["status"] == "PROJECTED" and int(r["game_id"]) >= 9100:
            m = round(r["projection"]["margin"]) + .5
            if abs(m) >= 5:
                out[names[r["game_id"]][:2]] = -m
    return out


def board(n, flip, tt=()):
    out = []
    for i, ((a, h), line) in enumerate(lines(n).items()):
        t, sign = 145.5, -1 if flip else 1
        rows = game(h, a, spread=f"{sign * line:g}", total=str(t), tth=f"{round(t - line) / 2:g}", tta=f"{round(t + line) / 2:g}", event_id=f"E{i}")
        fav = (sign * line) < 0
        rows[2].update(price_a="-170" if fav else "+145", price_b="+145" if fav else "-170")
        out += rows if i in tt else rows[:3]
    return out


def priced(card, extra):
    return ({(r["game_id"], m["market"]) for r in card["rows"] for m in r["markets"] if m["status"] == "PRICED_PAPER" and m["market"] != "total"}
            | {(l["game_id"], l["kind"]) for l in extra["ladders"]})


class WholeFile(unittest.TestCase):
    def test_reversed_board_without_team_totals_is_withheld(self):
        n = len(lines(13))
        self.assertGreaterEqual(n, 8)
        card, _, extra = build(board(13, False), 13)
        self.assertEqual(len(priced(card, extra)), 2 * n)                    # spread + moneyline, right way round
        card, _, extra = build(board(13, True), 13)
        self.assertEqual(priced(card, extra), set())
        self.assertEqual(sum(m["status"] == "PRICED_PAPER" for r in card["rows"] for m in r["markets"]), n)       # totals stay
        why = [m for _, m, w in extra["quotes_unmatched"] if w.startswith("FILE_ORIENTATION_CONFLICT")]
        self.assertEqual(sorted(why), sorted(["SPREAD", "ML"] * n))

    def test_reversed_games_without_team_totals_go_with_their_file(self):
        b = board(13, True, tt=(0, 1, 2))
        kept, refused = R.withhold_side_conflicts(b)
        self.assertEqual({x["market"] for x in kept}, {"TOTAL"})
        self.assertEqual({w.split(":")[0] for _, _, w in refused}, {"SIDE_ORIENTATION_CONFLICT", "FILE_ORIENTATION_CONFLICT"})

    def test_one_bad_game_does_not_condemn_the_file(self):
        b = board(13, False, tt=range(8))
        b[0].update(line=f"{-float(b[0]['line']):g}")
        kept, refused = R.withhold_side_conflicts(b)
        self.assertEqual({g for g, _, _ in refused}, {f"{b[0]['away']} @ {b[0]['home']}"})
        self.assertTrue(any(x["market"] == "SPREAD" and x["event_id"] == "E12" for x in kept) or len(kept) == len(b) - 4)


class OneGame(unittest.TestCase):
    def reversed_rows(self):
        g = game(spread="+8", total="149.5", tth="78.5", tta="70.5", event_id="E1")
        g[2].update(price_a="+160", price_b="-178")
        return g

    def test_a_ladder_of_team_totals_still_shows_the_side(self):
        g = self.reversed_rows() + [row("TT_HOME", "90.5", "+240", "-300", event_id="E1"), row("TT_AWAY", "60.5", "-300", "+240", event_id="E1")]
        kept, _ = R.withhold_side_conflicts(g)
        self.assertEqual({x["market"] for x in kept}, {"TOTAL"})

    def test_team_totals_without_an_event_id_still_count(self):
        g = self.reversed_rows()
        for x in g[3:]:
            del x["event_id"]
        self.assertEqual({x["market"] for x in R.withhold_side_conflicts(g)[0]}, {"TOTAL"})

    def test_moneyline_against_team_totals_without_a_spread(self):
        self.assertEqual({x["market"] for x in R.withhold_side_conflicts(self.reversed_rows()[1:])[0]}, {"TOTAL"})

    def test_a_heavy_favourite_moneyline_still_shows_the_side(self):
        g = game(event_id="E1")[:3]                                            # home -5.5
        g[2].update(price_a="+3000", price_b="-10000")
        self.assertEqual({x["market"] for x in R.withhold_side_conflicts(g)[0]}, {"TOTAL"})


class FirstHalf(unittest.TestCase):
    def run1(self, *h):
        with tempfile.TemporaryDirectory() as d:
            _, _, extra = T.run(d, board_rows=game(event_id="E1") + [row(*x, event_id="E1", period="1H") for x in h],
                                totals_order_verified=True)
        c = extra["c1h_shadow"]
        return {r["market"] for r in c["rows"]}, {(s["market"], s["reason"].split(":")[0]) for s in c["skipped"]}

    def test_a_first_half_signed_the_other_way_is_withheld_and_its_total_kept(self):
        total, code = ("TOTAL", "70.5", "-110", "-110"), "SIDE_ORIENTATION_CONFLICT_1H"
        for bad in ([("SPREAD", "+3", "-110", "-110")], [("ML", "", "+140", "-165")],
                    [("TT_HOME", "34.5", "-110", "-110"), ("TT_AWAY", "36.5", "-110", "-110")]):
            with self.subTest(bad=bad):
                rows, skipped = self.run1(total, *bad)
                self.assertEqual((rows, skipped), ({"TOTAL"}, {(m, code) for m, *_ in bad}))
        rows, skipped = self.run1(total, ("SPREAD", "+3", "-110", "-110"), ("TT_HOME", "36.5", "-110", "-110"))
        self.assertEqual((rows, skipped), ({"TOTAL"}, {("SPREAD", code), ("TT_HOME", code)}))   # the whole half is in doubt

    def test_a_consistent_or_near_even_first_half_is_priced(self):
        good = [("SPREAD", "-3", "-110", "-110"), ("ML", "", "-165", "+140"), ("TT_HOME", "36.5", "-110", "-110"),
                ("TT_AWAY", "34.5", "-110", "-110"), ("TT_HOME", "30.5", "-280", "+230"), ("TT_AWAY", "40.5", "+230", "-280")]
        self.assertEqual(self.run1(*good), ({"SPREAD", "ML", "TT_HOME", "TT_AWAY"}, set()))
        self.assertEqual(self.run1(("SPREAD", "+0.5", "-120", "+100"))[0], {"SPREAD"})


if __name__ == "__main__":
    unittest.main()
