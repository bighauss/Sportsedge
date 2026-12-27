"""Injury rows and review clocks, attacked (Dec 26 2026). PAPER / 0u. Made-up players, no provider calls.

Unknown stays unknown and is named: a row that cannot be applied is listed on the card, and a review never vouches
for a team, a player or a day it did not cover.
"""
import copy, datetime as dt, json, os, sys, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cfb_injury_intake as INJ
import cfb_run_it as R
import test_cfb_run_it as F

NOW = dt.datetime.fromisoformat("2026-11-21T17:00:00+00:00")
FRESH, OLD = "2026-11-21T15:00:00Z", "2026-11-11T15:00:00Z"
QB = {"team": "Michigan", "player": "Q One", "role": "QB", "status": "OUT"}


def manual(teams=("UCLA",), rows=(), at=FRESH):
    return {"schema": INJ.SCHEMA, "reviewed_utc": at, "teams_reviewed": list(teams), "injuries": list(rows)}


def go(rows=(), at=FRESH, doc=None, **more):
    i = copy.deepcopy(dict(F.INTAKE, injuries=copy.deepcopy(list(rows)) if isinstance(rows, (list, tuple)) else rows, **more))
    if at:
        i["injuries_reviewed_utc"] = at
    cap = F.fixture()
    card, projs, wh, ctx = R.run(i, cap, NOW, lambda *_: cap["_weather"], injury_file=(doc, "x.json") if doc else None)
    return projs[0]["margin"] if projs else None, " | ".join(f"{a}: {b}" for a, b in wh), (card, projs, wh, ctx, i)


def reasons(out):
    card, projs, wh, ctx, i = out
    return R.to_doc(card, projs, wh, i, NOW, [])["card"]["eligibility"]["reasons"]


BASE, HURT = go()[0], go([QB])[0]


class InlineRows(unittest.TestCase):
    """The lines intake's own injury rows, with no manual file."""

    def test_a_team_name_that_is_not_cfbds_spelling_still_reaches_the_team(self):
        self.assertAlmostEqual(BASE - HURT, 5.5)
        self.assertEqual(go([dict(QB, team="michigan ")])[0], HURT)

    def test_a_team_that_matches_nothing_is_named_not_dropped(self):
        margin, wh, _ = go([dict(QB, team="Nowhere State")])
        self.assertEqual(margin, BASE)
        self.assertIn("Nowhere State: INJURY_ROW_NOT_APPLIED: Q One", wh)
        _, wh, _ = go(doc=manual(["Nowhere State"], [dict(team="Nowhere State", player="Z", position="QB", status="OUT")]))
        self.assertIn("Nowhere State: INJURY_ROW_NOT_APPLIED: Z", wh)

    def test_one_quarterback_penalty_per_team_and_one_row_per_player(self):
        for other in ("Q Two", "q. one"):
            margin, wh, _ = go([QB, dict(QB, player=other)])
            self.assertEqual(margin, HURT, other)
        self.assertIn("Michigan: INJURY_ROW_NOT_APPLIED: Q Two", go([QB, dict(QB, player="Q Two")])[1])
        two_ol = [dict(QB, player=None, role="OL"), dict(QB, player=None, role="OL")]      # unnamed rows are not one player
        self.assertAlmostEqual(BASE - go(two_ol)[0], 1.5)

    def test_two_statuses_for_one_player_apply_neither(self):
        for pair in ([QB, dict(QB, status="PROBABLE")], [dict(QB, status="PROBABLE"), QB]):
            margin, wh, _ = go(pair)
            self.assertEqual(margin, BASE)
            self.assertIn("Michigan: INJURY_ROW_NOT_APPLIED: Q One", wh)

    def test_status_text(self):
        self.assertEqual(go([dict(QB, status="out ")])[0], HURT)
        margin, wh, _ = go([dict(QB, status="Out for season")])         # not one of the statuses: named, never guessed
        self.assertEqual(margin, BASE)
        self.assertIn("Michigan: INJURY_ROW_NOT_APPLIED: Q One", wh)

    def test_unreadable_rows_refuse_by_name(self):
        for rows in (None, {"a": 1}, ["x"], [dict(QB, team=None)], [dict(QB, role="OL", impact=float("nan"))],
                     [dict(QB, role="OL", impact="abc")], [dict(QB, role="OL", impact=True)]):
            with self.subTest(rows=rows), self.assertRaisesRegex(R.Fail, "INJURY_INTAKE_"):
                go(rows)
        self.assertAlmostEqual(BASE - go([dict(QB, role="OL", impact="-2")])[0], 2.0)

    def test_manual_file_overrides_the_same_player_spelled_differently(self):
        margin, _, _ = go([dict(QB, player="q. one")], doc=manual(["Michigan"], [dict(team="Michigan", player="Q One", position="QB", status="PROBABLE")]))
        self.assertEqual(margin, BASE)

    def test_manual_file_with_two_statuses_or_a_bad_impact_is_refused(self):
        row = dict(team="Michigan", player="Q One", position="QB", status="OUT")
        for bad, code in (([row, dict(row, player="q one", status="PROBABLE")], "CONFLICTS"), ([dict(row, impact=float("nan"))], "IMPACT"),
                          ([dict(row, impact="x")], "IMPACT")):
            with tempfile.TemporaryDirectory() as d, self.assertRaisesRegex(INJ.InjuryFileError, code):
                p = os.path.join(d, "i.json")
                with open(p, "w") as f:
                    json.dump(manual(["Michigan"], bad), f)
                INJ.load_manual(p)


class ReviewClocks(unittest.TestCase):
    """Whose review vouches for a row, and for how long."""

    def test_an_inline_row_never_takes_the_manual_files_clock(self):
        for teams in (["UCLA"], ["UCLA", "Michigan"]):          # the file reviewed another team, or this team without him
            for at in (None, "not-a-time", "2026-11-22T00:00:00Z"):
                with self.subTest(teams=teams, at=at):
                    margin, wh, (_, _, _, ctx, _) = go([QB], at, manual(teams))
                    self.assertIsNone(margin)
                    self.assertIn("INJURY_VINTAGE_UNVERIFIABLE -> Michigan", wh)
                    self.assertEqual(ctx["injuries"], [])

    def test_an_inline_row_with_its_own_good_clock_still_counts(self):
        self.assertEqual(go([QB], FRESH, manual(["UCLA"]))[0], HURT)

    def test_a_row_the_manual_file_repeats_takes_the_manual_clock(self):
        doc = manual(["Michigan"], [dict(team="Michigan", player="Q One", position="QB", status="OUT")])
        self.assertEqual(go([QB], None, doc)[0], HURT)

    def test_only_the_team_without_a_clock_is_withheld(self):
        doc = manual(["UCLA"], [dict(team="UCLA", player="U One", position="QB", status="OUT")])
        margin, wh, (_, _, _, ctx, _) = go([dict(QB, team="LSU")], None, doc)
        self.assertAlmostEqual(margin - BASE, 5.5)
        self.assertEqual([r["team"] for r in ctx["injuries"]], ["UCLA"])

    def test_a_review_older_than_a_day_moves_nothing_and_covers_nobody(self):
        edge = (NOW - dt.timedelta(hours=24)).isoformat()
        past = (NOW - dt.timedelta(hours=24, seconds=1)).isoformat()
        self.assertEqual(go([QB], edge)[0], HURT)
        margin, wh, _ = go([QB], past)
        self.assertIsNone(margin)
        self.assertIn("INJURY_VINTAGE_UNVERIFIABLE -> Michigan: injuries_reviewed_utc", wh)
        self.assertIn("older than 24 h", wh)
        row = dict(team="Michigan", player="Q One", position="QB", status="OUT")
        self.assertIsNone(go(doc=manual(["Michigan"], [row], OLD))[0])
        margin, _, out = go(doc=manual(["Michigan", "UCLA"], at=past))       # nothing to exclude: priced, and named
        self.assertEqual(margin, BASE)
        self.assertIn("INJURY_REVIEW_STALE", reasons(out))
        self.assertIn("INJURY_COVERAGE_PARTIAL: Michigan, UCLA", reasons(out))
        self.assertIn("injury coverage missing: Michigan, UCLA", out[1][0]["notes"])
        self.assertNotIn("INJURY_COVERAGE_PARTIAL: Michigan, UCLA", reasons(go(doc=manual(["Michigan", "UCLA"], at=edge))[2]))

    def test_a_live_bowl_run_refuses_a_review_older_than_a_day(self):
        start = dt.datetime(2026, 12, 17, 18, tzinfo=dt.timezone.utc)
        R._prospective_postseason_review(manual(at="2026-12-16T18:00:00Z"), start)
        with self.assertRaisesRegex(R.Fail, "INJURY_FILE_REVIEW_STALE"):
            R._prospective_postseason_review(manual(at="2026-12-16T17:59:59Z"), start)


class Coverage(unittest.TestCase):
    """Silence about a team is not a clean bill of health."""

    def test_no_list_of_reviewed_teams_covers_nobody(self):
        for more in ({}, {"injury_teams_reviewed": None}, {"injury_teams_reviewed": []}):
            with self.subTest(more=more):
                margin, _, out = go(**more)
                self.assertEqual(margin, BASE)                   # named, not withheld
                self.assertIn("INJURY_COVERAGE_PARTIAL: Michigan, UCLA", reasons(out))
                self.assertIn("injury coverage missing: Michigan, UCLA", out[1][0]["notes"])

    def test_a_list_in_the_lines_intake_is_read_under_cfbds_names(self):
        _, _, out = go(injury_teams_reviewed=["michigan", "UCLA", "Nowhere"])
        self.assertFalse([r for r in reasons(out) if r.startswith("INJURY_COVERAGE")])


if __name__ == "__main__":
    unittest.main()
