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


if __name__ == "__main__":
    unittest.main()
