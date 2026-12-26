"""EndzoneAPI intake guards (independent repro of Dot's Dec 26 audit findings). PAPER / 0u. Synthetic only."""
import copy, sys, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import endzone_dk_rows as E  # noqa: E402
from test_endzone_dk_rows import odds, p  # noqa: E402

ASOF = "2026-12-26T20:30:00Z"


def tweak(fn, **snap):
    d = copy.deepcopy(odds())
    fn(d["data"]); d["data"]["books"][0]["latest"].update(snap)
    return d


class GameGuards(unittest.TestCase):
    def refused(self, payload, why):
        rows, refused = E.endzone_game_rows([payload], ASOF)
        self.assertEqual(rows, [], why)
        self.assertEqual(len(refused), 1, why)

    def test_explicit_non_pregame_snapshot_refused(self):
        self.refused(tweak(lambda g: None, is_pregame=False), "is_pregame false")

    def test_pregame_true_or_absent_still_accepted(self):
        for payload in (odds(), tweak(lambda g: None, is_pregame=True)):
            rows, refused = E.endzone_game_rows([payload], ASOF)
            self.assertEqual((len(rows), refused), (1, []))

    def test_blank_or_self_matched_teams_refused(self):
        self.refused(tweak(lambda g: g.update(away_team="")), "blank away")
        self.refused(tweak(lambda g: g.update(home_team="  ")), "blank home")
        self.refused(tweak(lambda g: g.update(away_team="IND")), "self match")

    def test_nonpositive_total_refused(self):
        self.refused(tweak(lambda g: None, total=0), "zero total")
        self.refused(tweak(lambda g: None, total=-10.5), "negative total")

    def test_same_game_id_with_conflicting_identity_refused(self):
        older = tweak(lambda g: g.update(home_team="KC"), captured_at="2026-12-26T11:00:00Z")
        rows, refused = E.endzone_game_rows([older, odds()], ASOF)
        self.assertEqual(rows, [])
        self.assertTrue(any("conflicting event identity" in r["reason"] for r in refused))

    def test_same_game_id_consistent_vintages_keep_latest(self):
        older = tweak(lambda g: None, captured_at="2026-12-26T11:00:00Z", total=52.5)
        rows, refused = E.endzone_game_rows([older, odds()], ASOF)
        self.assertEqual(([r["total"] for r in rows], refused), ([53.5], []))


class PropGuards(unittest.TestCase):
    def test_explicit_non_pregame_prop_refused(self):
        x = dict(p(), is_pregame=False)
        rows, refused = E.endzone_rows([x], ASOF)
        self.assertEqual((rows, len(refused)), ([], 1))
        rows, _ = E.endzone_rows([dict(p(), is_pregame=True)], ASOF)
        self.assertEqual(len(rows), 1)


class FollowUps(unittest.TestCase):
    """Cases raised on #687 after the first guard PR (Dot, ChatGPT, independent review)."""
    def test_game_id_missing_blank_or_non_string_refused(self):
        for gid in (None, "", "   ", 401):
            rows, refused = E.endzone_game_rows([tweak(lambda g: g.update(game_id=gid))], ASOF)
            self.assertEqual((rows, len(refused)), ([], 1), gid)
        for gid in (None, "  "):
            rows, refused = E.endzone_rows([dict(p(), game_id=gid)], ASOF)
            self.assertEqual((rows, len(refused)), ([], 1), gid)

    def test_self_match_ignores_case_and_space(self):
        rows, refused = E.endzone_game_rows([tweak(lambda g: g.update(away_team=" ind "))], ASOF)
        self.assertEqual((rows, len(refused)), ([], 1))

    def test_equal_times_with_different_offsets_are_not_a_conflict(self):
        a = odds()
        b = tweak(lambda g: g.update(kickoff="2026-12-26T15:30:00-06:00"), captured_at="2026-12-26T06:05:47-06:00")
        rows, refused = E.endzone_game_rows([a, b], ASOF)
        self.assertEqual((len(rows), refused), (1, []))
        x, y = p(), dict(p(), captured_at="2026-12-26T04:05:52-06:00", scheduled_start="2026-12-26T15:30:00-06:00")
        rows, refused = E.endzone_rows([x, y], ASOF)
        self.assertEqual((len(rows), refused), (1, []))

    def test_different_quotes_at_the_same_instant_still_conflict(self):
        rows, refused = E.endzone_rows([p(), dict(p(), over_odds=-120)], ASOF)
        self.assertEqual(rows, [])
        self.assertTrue(any(r["reason"] == "conflicting latest quotes" for r in refused))

    def test_oversized_integers_refused_not_crash(self):
        rows, refused = E.endzone_rows([dict(p(), over_odds=10 ** 400)], ASOF)
        self.assertEqual((rows, len(refused)), ([], 1))
        rows, refused = E.endzone_game_rows([tweak(lambda g: None, ml_home=10 ** 400)], ASOF)
        self.assertEqual((rows, len(refused)), ([], 1))

    def test_one_name_two_ids_or_one_id_two_names_held(self):
        rows, refused = E.endzone_rows([p(), dict(p(), gsis_id="00-Z", line=40.5,
                                                  captured_at="2026-12-26T09:00:00Z")], ASOF)
        self.assertEqual(rows, [])
        self.assertEqual(sum(r["reason"].startswith("ambiguous player identity") for r in refused), 2)
        rows, refused = E.endzone_rows([p(), dict(p(name="B"), gsis_id="00-A", captured_at="2026-12-26T09:00:00Z")], ASOF)
        self.assertEqual(rows, [])
        self.assertEqual(sum(r["reason"].startswith("ambiguous player identity") for r in refused), 2)

    def test_same_name_same_id_vintages_keep_latest(self):
        rows, refused = E.endzone_rows([p(), dict(p(), line=40.5, captured_at="2026-12-26T09:00:00Z")], ASOF)
        self.assertEqual(([r["line"] for r in rows], refused), ([50.5], []))

    def test_malformed_event_is_refused_and_the_next_valid_one_survives(self):
        for bad in (None, 7, {"data": None}, {"data": {"books": None}}, {"data": {"books": [None]}},
                    {"data": {"books": "dk"}}, {"data": {"away_team": "A", "home_team": "B",
                                                        "books": [{"bookmaker": "draftkings", "latest": 3}]}}):
            rows, refused = E.endzone_game_rows([bad, odds()], ASOF)
            self.assertEqual((len(rows), len(refused)), (1, 1), bad)

    def test_malformed_prop_is_refused_and_the_next_valid_one_survives(self):
        for bad in (None, "x", dict(p(), game_id=["a"]), dict(p(), gsis_id={"x": 1})):
            rows, refused = E.endzone_rows([bad, p()], ASOF)
            self.assertEqual((len(rows), len(refused)), (1, 1), bad)

    def test_whole_number_lines_are_accepted(self):
        rows, refused = E.endzone_game_rows([tweak(lambda g: None, spread_home=-3, spread_away=3, total=44)], ASOF)
        self.assertEqual(([(r["spread"], r["total"]) for r in rows], refused), ([(-3.0, 44.0)], []))
        rows, refused = E.endzone_rows([dict(p(), line=4)], ASOF)
        self.assertEqual(([r["line"] for r in rows], refused), ([4.0], []))

    def test_zero_or_negative_prop_line_refused(self):
        for bad in (0, -0.5, -10.5):
            rows, refused = E.endzone_rows([dict(p(), line=bad)], ASOF)
            self.assertEqual((rows, len(refused)), ([], 1), bad)

    def test_player_identity_is_checked_across_markets_of_one_game(self):
        a = p(); b = dict(p(), market="player_receptions", line=4.5, gsis_id="00-OTHER")
        rows, refused = E.endzone_rows([a, b], ASOF)
        self.assertEqual(rows, [])
        self.assertEqual(sum(r["reason"].startswith("ambiguous player identity") for r in refused), 2)

    def test_conflicting_scheduled_start_for_one_game_refuses_its_props(self):
        b = dict(p(name="B"), gsis_id="00-B", scheduled_start="2026-12-26T22:30:00Z")
        rows, refused = E.endzone_rows([p(), b], ASOF)
        self.assertEqual(rows, [])
        self.assertEqual(sum(r["reason"] == "conflicting scheduled start for the game" for r in refused), 2)
        same = dict(p(name="B"), gsis_id="00-B", scheduled_start="2026-12-26T15:30:00-06:00")
        rows, refused = E.endzone_rows([p(), same], ASOF)
        self.assertEqual((len(rows), refused), (2, []))


if __name__ == "__main__":
    unittest.main()
