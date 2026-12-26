"""Tests for grade_runit (synthetic fixtures only; not real results or prices)."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import grade_runit as G  # noqa: E402


def comp(abbr, side, score, qs):
    return {"homeAway": side, "team": {"abbreviation": abbr}, "score": str(score),
            "linescores": [{"value": q} for q in qs]}


def event(eid, away, home, status="STATUS_FINAL"):
    return {"id": eid, "status": {"type": {"name": status}},
            "competitions": [{"competitors": [comp(*away), comp(*home)]}]}


SB = {"events": [
    event("1", ("AAA", "away", 13, [7, 0, 3, 0, 3]), ("BBB", "home", 13, [0, 7, 3, 0, 3])),   # OT tie, 1H 7-7
    event("2", ("WSH", "away", 24, [10, 7, 0, 7]), ("LAR", "home", 20, [3, 3, 7, 7])),        # aliases
    event("3", ("CCC", "away", 0, []), ("DDD", "home", 0, []), status="STATUS_SCHEDULED"),
    event("4", ("EEE", "away", 10, [10]), ("FFF", "home", 3, [3])),                            # 1 period only
    event("5", ("GGG", "away", 1, [1, 0, 0, 0]), ("HHH", "home", 0, [0, 0, 0, 0])),
    event("6", ("GGG", "away", 2, [1, 1, 0, 0]), ("HHH", "home", 0, [0, 0, 0, 0])),            # duplicate key
]}
BOX = {"header": {"id": "2"}, "boxscore": {"players": [{"statistics": [
    {"name": "passing", "labels": ["C/ATT", "YDS", "TD"], "athletes": [
        {"athlete": {"displayName": "Pat Passer"}, "stats": ["20/30", "250", "2"]}]},
    {"name": "rushing", "labels": ["CAR", "YDS"], "athletes": [
        {"athlete": {"displayName": "Ron Runner"}, "stats": ["15", "60"]},
        {"athlete": {"displayName": "Ron Runner Jr."}, "stats": ["2", "5"]}]},
    {"name": "receiving", "labels": ["REC", "YDS"], "athletes": [
        {"athlete": {"displayName": "Ron Runner"}, "stats": ["3", "40"]}]}]}]}}


def row(sel, market, game="WAS@LA", odds=-110, kind="game"):
    return dict(game=game, market=market, selection=sel, odds=odds, kind=kind)


class Settle(unittest.TestCase):
    def setUp(self):
        self.fin = G.finals(SB)
        self.boxes = {"2": G.box_stats(BOX)}

    def s(self, r):
        return G.settle(r, self.fin, self.boxes)[0]

    def test_alias_and_full_game_markets(self):
        self.assertEqual(self.s(row("WAS -3.5", "Spread")), "WIN")       # 24-20
        self.assertEqual(self.s(row("LA +4", "Spread")), "PUSH")
        self.assertEqual(self.s(row("LA +3.5", "Alt Spread")), "LOSS")
        self.assertEqual(self.s(row("Over 44", "Total")), "PUSH")
        self.assertEqual(self.s(row("Under 43.5", "Alt Total")), "LOSS")
        self.assertEqual(self.s(row("LA ML", "Moneyline")), "LOSS")
        self.assertEqual(self.s(row("WAS TT Over 23.5", "Team Total")), "WIN")
        self.assertEqual(self.s(row("LA TT Under 20.5", "Team Total")), "WIN")

    def test_first_half_markets(self):
        self.assertEqual(self.s(row("WAS 1H -10.5", "1H Spread")), "WIN")   # 1H 17-6
        self.assertEqual(self.s(row("1H Under 23", "1H Total")), "PUSH")
        self.assertEqual(self.s(row("LA 1H TT Over 5.5", "1H Team Total")), "WIN")
        self.assertEqual(self.s(row("LA 1H ML", "1H ML")), "LOSS")

    def test_ot_tie_and_1h_tie_push(self):
        self.assertEqual(self.s(row("AAA ML", "Moneyline", "AAA@BBB")), "PUSH")
        self.assertEqual(self.s(row("BBB 1H ML", "1H ML", "AAA@BBB")), "PUSH")
        self.assertEqual(self.s(row("Over 25.5", "Total", "AAA@BBB")), "WIN")   # OT counts

    def test_fail_closed(self):
        self.assertEqual(G.settle(row("CCC ML", "Moneyline", "CCC@DDD"), self.fin)[1], "NOT_FINAL:STATUS_SCHEDULED")
        self.assertEqual(G.settle(row("EEE 1H ML", "1H ML", "EEE@FFF"), self.fin)[1], "NO_1H_SCORES")
        self.assertEqual(G.settle(row("GGG ML", "Moneyline", "GGG@HHH"), self.fin)[1], "DUPLICATE_GAME")
        self.assertEqual(G.settle(row("X ML", "Moneyline", "X@Y"), self.fin)[1], "GAME_NOT_FOUND")
        self.assertEqual(G.settle(row("ZZZ -3", "Spread"), self.fin)[1], "UNPARSED_SELECTION")

    def test_props(self):
        p = lambda sel, game="WAS@LA": G.settle(row(sel, sel.split("+ ")[1], game, kind="prop"), self.fin, self.boxes)
        self.assertEqual(p("Pat Passer 250+ Pass Yds"), ("WIN", ""))        # >= threshold
        self.assertEqual(p("Pat Passer 3+ Pass TDs"), ("LOSS", ""))
        self.assertEqual(p("Ron Runner 100+ Rush+Rec Yds"), ("WIN", ""))    # 60 + 40
        self.assertEqual(p("Pat Pa… 200+ Pass Yds"), ("WIN", ""))           # unique prefix
        self.assertEqual(p("Ron Ru… 10+ Rush Yds")[1], "PLAYER_AMBIGUOUS")
        self.assertEqual(p("Nobody 10+ Rush Yds")[1], "PLAYER_NOT_FOUND")
        self.assertEqual(p("Pat Passer 10+ Rec Yds")[1], "STAT_MISSING")
        self.assertEqual(p("Pat Passer 1+ Anytime TD")[1], "UNSUPPORTED_PROP")
        self.assertEqual(G.settle(row("Pat Passer 250+ Pass Yds", "Pass Yds", "AAA@BBB", kind="prop"),
                                  self.fin, self.boxes)[1], "NO_BOX_SCORE")


class GradeDir(unittest.TestCase):
    def test_grade_dir_sections_and_units(self):
        card = {"plays": [dict(row("WAS -3.5", "Spread", odds=-110), experimental_rank=1)],
                "withheld": [{"row": row("LA ML", "Moneyline", odds=250), "reason": "OWNER_ML_BAND: x"}]}
        led = [dict(row("WAS -3.5", "Spread"), second_opinion_rank=2, status="on_card"),
               dict(row("Over 44", "Total", odds=-105), second_opinion_rank=1, status="x"),
               dict(row("LA +4", "Spread"), second_opinion_rank=None),
               dict(row("WAS TT Over 1", "Team Total", odds=None), second_opinion_rank=3)]
        with tempfile.TemporaryDirectory() as d:
            Path(d, "experimental_card.json").write_text(json.dumps(card))
            Path(d, "ledger.jsonl").write_text("\n".join(json.dumps(x) for x in led))
            res = G.grade_dir(d, SB, [BOX])
        self.assertEqual(res["summary"]["experimental"]["W"], 1)
        self.assertAlmostEqual(res["summary"]["experimental"]["units"], 100 / 110, places=3)
        self.assertEqual(res["withheld"][0]["withheld_reason"], "OWNER_ML_BAND")
        self.assertEqual(res["summary"]["withheld"]["units"], -1.0)
        self.assertEqual([x["second_opinion_rank"] for x in res["second_opinion"]], [1, 2])   # sorted, unpriced dropped
        self.assertEqual(res["summary"]["second_opinion_all"], dict(W=1, L=0, P=1, NO_RESULT=0, n=2, units=0.909))


if __name__ == "__main__":
    unittest.main()
