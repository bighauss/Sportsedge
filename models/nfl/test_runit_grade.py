"""Grading runit cards (experimental / validated / leans) through the two-source ESPN + nflverse grader. PAPER/0u."""
import csv
import io
import json
import os
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import runit_grade as G                                   # noqa: E402
from sportsedge.validation import espn_paper_grade_bridge as bridge, nfl_frozen_csv   # noqa: E402

ASOF = "2026-12-13T15:00:00Z"
KICK = "2026-12-13T18:00:00Z"


def lrow(game, market, sel, odds, **kw):
    return dict(dict(game=game, kind="game", market=market, selection=sel, odds=odds, model_p=0.55,
                     raw_ev=0.03, blended_ev=0.01, note="", status="negative_ev"), **kw)


def summary(eid, home, away, hid, aid, hq, aq, final=True):
    def side(name, ab, ident, q):
        return dict(homeAway=name, team={"id": ident, "abbreviation": ab}, score=sum(q),
                    linescores=[{"value": v} for v in q])
    st = {"completed": final, "name": "STATUS_FINAL" if final else "STATUS_SCHEDULED"}
    return {"header": {"id": eid, "competitions": [dict(id=eid, date=KICK, status={"type": st},
            competitors=[side("home", home, hid, hq), side("away", away, aid, aq)])]}}


class RunitGrade(unittest.TestCase):
    def setUp(self):
        t = TemporaryDirectory(); self.addCleanup(t.cleanup)
        self.tmp = Path(t.name)
        run = self.tmp / "run"; run.mkdir()
        rows = [lrow("DEN@NYJ", "Spread", "NYJ +3", -111, second_opinion_rank=1),
                lrow("LA@SF", "Total", "Under 44.5", -110),
                lrow("TEN@DET", "1H Spread", "TEN 1H +6.5", -103),
                dict(lrow("TEN@DET", "Rec Yds", "A B 60+ Rec Yds", -120), kind="prop", second_opinion_rank=2)]
        (run / "ledger.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
        exp = [dict(rows[0], experimental_rank=1), dict(rows[1], experimental_rank=2),
               dict(rows[2], experimental_rank=3)]
        (run / "experimental_card.json").write_text(json.dumps({"plays": exp, "withheld": []}))
        (run / "manifest.json").write_text(json.dumps({"asof_utc": ASOF, "config": {}}))
        self.run = run
        self.games = ("game_id,season,week,gameday,away_team,away_score,home_team,home_score,espn\n"
                      "a,2026,14,2026-12-13,DEN,20,NYJ,21,401\n"
                      "b,2026,14,2026-12-13,LA,24,SF,17,402\n"
                      "c,2026,14,2026-12-13,TEN,10,DET,31,403\n").encode()
        self.espn = {"401": summary("401", "NYJ", "DEN", "20", "7", [7, 7, 0, 7], [3, 7, 3, 7]),
                     "402": summary("402", "SF", "LAR", "25", "14", [0, 7, 3, 7], [7, 10, 0, 7]),
                     "403": summary("403", "DET", "TEN", "8", "10", [14, 7, 7, 3], [0, 3, 7, 0])}

    def write(self, name, raw):
        p = self.tmp / "in" / name; p.parent.mkdir(exist_ok=True); p.write_bytes(raw); return p

    def prepare(self, stream="experimental", espn=None, games=None):
        espn = self.espn if espn is None else espn
        ep = [(self.write(f"s{k}.json", json.dumps(v).encode()), "2026-12-14T03:00:00Z") for k, v in espn.items()]
        gp = (self.write("games.csv", games or self.games), "2026-12-14T03:30:00Z")
        out = self.tmp / "grade"
        return G.prepare(self.run, stream, gp, ep, out)

    def grade(self, plan):
        return bridge.dry_run(plan, now=datetime(2026, 12, 14, 4, tzinfo=timezone.utc), include_intake_rows=True)

    def test_export_holds_the_exact_stream_in_the_frozen_csv_format(self):
        raw, rows = G.export_csv(self.run, "experimental")
        rd = list(csv.DictReader(io.StringIO(raw.decode())))
        self.assertEqual(list(rd[0]), nfl_frozen_csv.HEADER)
        self.assertEqual([r["selection"] for r in rd], ["NYJ +3", "Under 44.5", "TEN 1H +6.5"])
        self.assertEqual({r["status"] for r in rd}, {"on_card"})
        self.assertEqual([r["selection"] for r in G.export_csv(self.run, "leans")[1]], ["NYJ +3", "A B 60+ Rec Yds"])
        with self.assertRaises(ValueError):
            G.export_csv(self.run, "everything")

    def test_two_source_grade_with_rams_alias_and_half(self):
        rep = self.grade(self.prepare())
        self.assertEqual(rep["second_source"], "NFLVERSE_GAMES_CSV")
        got = {r["csv_row"]: r["status"] for r in rep["csv_rows"]}
        # NYJ 21-20 covers +3; LA@SF 41 total -> Under 44.5 wins (LAR alias); TEN 1H 3-21 loses +6.5
        self.assertEqual(got, {1: "W", 2: "W", 3: "L"})
        s = G.summarize(rep, G.export_csv(self.run, "experimental")[1])
        self.assertEqual((s["W"], s["L"], s["P"], s["ungraded"]), (2, 1, 0, 0))
        self.assertAlmostEqual(s["paper_units_1u"], 100 / 111 + 100 / 110 - 1, places=6)

    def test_d2_original_labels_grade_with_two_sources_and_unknown_dst_holds(self):
        base = dict(home="NYJ", away="DEN", period="FG", side="home", p_a=.6, p_b=.4,
                    p_push=0., market_a=.5, ev_a=.1, ev_b=-.1, price_a="-110", price_b="-110")
        rows = [dict(base, market="spread", original_market="Alt Spread", line="-0.5"),
                dict(base, market="total", original_market="Alt Total", line="40.5"),
                dict(base, market="team_total", original_market="Alt Team Total", line="20.5"),
                dict(base, market="defensive_touchdowns", original_market="Anytime TD", line="0.5",
                     selection="over", price_b="", ev_b=None)]
        (self.run / "d2.json").write_text(json.dumps({"freeze_utc": ASOF, "rows": rows}))
        rep = self.grade(self.prepare(stream="d2"))
        self.assertEqual([r["status"] for r in rep["csv_rows"]], ["W", "L", "W", "L", "W", "L", "NO_GRADER"])
        self.assertEqual([r["market"] for r in rep["csv_rows"]],
                         ["Alt Spread"]*2 + ["Alt Total"]*2 + ["Alt Team Total"]*2 + ["Anytime TD"])

    def test_runner_team_totals_and_first_half_extras_are_graded(self):
        """extra_markets selections ("TEN TT Over 10.5", "TEN 1H TT Under 3.5", 1H alt lines) settle, they are not blocked."""
        exp = [("Team Total", "TEN TT Over 9.5", "W"), ("Team Total", "TEN TT Under 9.5", "L"),
               ("Team Total", "DET TT Over 31", "P"),
               ("1H Team Total", "TEN 1H TT Over 3.5", "L"), ("1H Team Total", "DET 1H TT Over 20.5", "W"),
               ("1H Alt Spread", "TEN 1H +20.5", "W"), ("1H Alt Spread", "DET 1H -20.5", "L"),
               ("1H Alt Total", "1H Over 23.5", "W"), ("1H Alt Total", "1H Under 23.5", "L"),
               ("Team Total", "NYJ TT Over 9.5", "PICK_EVIDENCE_BLOCKED"),       # not a team of this game
               ("1H Team Total", "TEN TT Over 3.5", "PICK_EVIDENCE_BLOCKED"),    # period missing in the selection
               ("Team Total", "TEN 1H TT Over 3.5", "PICK_EVIDENCE_BLOCKED")]    # period contradicts the market
        plays = [dict(lrow("TEN@DET", m, sel, -110), experimental_rank=i) for i, (m, sel, _) in enumerate(exp, 1)]
        (self.run / "experimental_card.json").write_text(json.dumps({"plays": plays, "withheld": []}))
        got = [r["status"] for r in self.grade(self.prepare())["csv_rows"]]
        self.assertEqual(got, [w for *_, w in exp])

    def test_every_runner_game_market_has_a_grader_label(self):
        import runit_nfl
        self.assertEqual(set(runit_nfl.FAMILY) - set(nfl_frozen_csv.GAME_MARKETS), set())

    def test_duplicate_espn_event_receipts_cannot_silently_overwrite(self):
        first = summary("401", "NYJ", "DEN", "20", "7", [7, 7, 0, 10], [3, 7, 3, 7])
        good = self.espn["401"]
        espn = [(self.write("conflicting401.json", json.dumps(first).encode()),
                 "2026-12-14T02:30:00Z"),
                (self.write("valid401.json", json.dumps(good).encode()),
                 "2026-12-14T03:00:00Z")]
        espn += [(self.write(f"valid{k}.json", json.dumps(v).encode()),
                  "2026-12-14T03:00:00Z") for k,v in self.espn.items() if k != "401"]
        gp = (self.write("games.csv", self.games), "2026-12-14T03:30:00Z")
        for i, receipts in enumerate((espn, list(reversed(espn)), espn + [espn[1]])):
            with self.subTest(order=i):
                plan = G.prepare(self.run, "experimental", gp, receipts, self.tmp / f"grade{i}")
                got = {r["csv_row"]: r["status"] for r in self.grade(plan)["csv_rows"]}
                self.assertEqual(got, {1: "PICK_EVIDENCE_BLOCKED", 2: "W", 3: "L"})

    def test_d2_first_half_market_labels_settle_on_first_half(self):
        base = dict(home="DET", away="TEN", period="1H", side="home", p_a=.6, p_b=.4,
                    p_push=0., market_a=.5, ev_a=.1, ev_b=-.1, price_a="-110", price_b="-110")
        rows = [dict(base, market="spread", original_market="1H Spread", line="-6.5"),
                dict(base, market="total", original_market="1H Total", line="24.5"),
                dict(base, market="moneyline", original_market="1H ML", line=""),
                dict(base, market="moneyline", original_market="1H ML", period="FG", line="")]
        (self.run / "d2.json").write_text(json.dumps({"freeze_utc": ASOF, "rows": rows}))
        graded = self.grade(self.prepare(stream="d2"))["csv_rows"]
        self.assertEqual([r["status"] for r in graded], ["W", "L", "L", "W", "W", "L", "NO_GRADER", "NO_GRADER"])
        self.assertEqual([r["market"] for r in graded], ["1H Spread"]*2 + ["1H Total"]*2 + ["1H ML"]*2
                         + ["UNKNOWN_ORIGINAL_MARKET"]*2)

    def test_second_source_disagreement_holds(self):
        games = self.games.replace(b"DEN,20,NYJ,21", b"DEN,20,NYJ,24")
        got = {r["csv_row"]: r["status"] for r in self.grade(self.prepare(games=games))["csv_rows"]}
        self.assertEqual(got[1], "SECOND_SOURCE_SCORE_MISMATCH")

    def test_missing_final_is_pending_and_props_are_named(self):
        espn = dict(self.espn, **{"401": summary("401", "NYJ", "DEN", "20", "7", [0] * 4, [0] * 4, final=False)})
        rep = self.grade(self.prepare(stream="leans", espn=espn))
        got = {r["csv_row"]: r["status"] for r in rep["csv_rows"]}
        self.assertEqual(got, {1: "PENDING_FINAL", 2: "PLAYER_ID_BLOCKED"})

    def test_team_code_mismatch_is_not_auto_reviewed(self):
        espn = dict(self.espn, **{"401": summary("401", "NYJ", "MIA", "20", "7", [7] * 4, [3] * 4)})
        plan = json.loads(Path(self.prepare(espn=espn)).read_text())
        self.assertFalse(plan["games"]["DEN@NYJ"]["ids_reviewed"])


    def test_within_days_uses_eastern_date_for_primetime_utc_rollover(self):
        # Sunday Nov 22, 2026 7:30 PM EST = Monday Nov 23, 2026 00:30:00Z (45 min before SNF kickoff).
        # nflverse gameday is local US Eastern date 2026-11-22; UTC date rollover must NOT drop the game.
        self.assertTrue(G._within_days("2026-11-22", "2026-11-23T00:30:00Z", 7))
        # Thursday Nov 26, 2026 8:00 PM EST = Friday Nov 27, 2026 01:00:00Z (TNF pregame).
        self.assertTrue(G._within_days("2026-11-26", "2026-11-27T01:00:00Z", 7))
        # Previous day's game in ET is still excluded.
        self.assertFalse(G._within_days("2026-11-21", "2026-11-23T00:30:00Z", 7))
        # Invalid/missing gameday or asof fails closed (False).
        self.assertFalse(G._within_days(None, "2026-11-23T00:30:00Z", 7))
        self.assertFalse(G._within_days("2026-11-22", "not-a-timestamp", 7))

    def test_within_days_deterministic(self):
        a = G._within_days("2026-11-22", "2026-11-23T00:30:00Z", 7)
        b = G._within_days("2026-11-22", "2026-11-23T00:30:00Z", 7)
        self.assertEqual(a, b)

if __name__ == "__main__":
    unittest.main()
