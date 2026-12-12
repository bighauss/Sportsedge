"""Owner scope (Dec 12 2026): CFB props and alts are not priced; moneylines only -179..+199; no play past +250."""
import datetime as dt, os, sys, unittest
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import cfb_run_it as R  # noqa: E402
from test_cfb_run_it import INTAKE, fixture  # noqa: E402


def go(intake=INTAKE):
    cap = fixture()
    return R.run(intake, cap, dt.datetime.fromisoformat("2026-11-21T15:00:00+00:00"), lambda *_: cap["_weather"])


class CfbOwnerScope(unittest.TestCase):
    def test_props_refused_with_reason(self):
        card, _, wh, _ = go()
        self.assertFalse([r for r in card if r["market"].startswith("Prop")])
        self.assertIn(("UCLA @ Michigan", R.NO_PROPS_REASON + ": Wayne Knight rush_yds"), wh)

    def test_ml_band_refuses_minus_180_quote_whole(self):
        card, _, wh, _ = go()       # fixture ML: Michigan +150 / UCLA -180
        self.assertFalse([r for r in card if r["market"] == "ML"])
        self.assertTrue(any("OWNER_ML_BAND" in why for _, why in wh))

    def test_in_band_ml_kept_and_long_tt_refused(self):
        kept, refused = R.apply_owner_price_scope(
            [{"gameId": 1, "market": "ML", "game": "g", "odds": 150},
             {"gameId": 1, "market": "ML", "game": "g", "odds": -170},
             {"gameId": 1, "market": "Michigan TT", "game": "g", "odds": 260},
             {"gameId": 1, "market": "Michigan TT", "game": "g", "odds": -350}])
        self.assertEqual([r["odds"] for r in kept], [150, -170])
        self.assertEqual([why.split(": ")[:2] for _, why in refused], [["Michigan TT", "OWNER_MAX_PRICE"]])

    def test_excluded_team_game_withheld_with_reason(self):
        import copy
        intake = copy.deepcopy(INTAKE)
        intake["lines"] = [dict(L) for L in intake["lines"]]
        intake["lines"][0]["awayTeam"] = "Northwestern"
        card, projs, wh, _ = go(intake)
        self.assertIn(("Northwestern @ " + INTAKE["lines"][0]["homeTeam"], R.OS.EXCLUSION_REASON), wh)
        self.assertFalse([r for r in card if "Northwestern" in r.get("game", "")])

    def test_defaults(self):
        self.assertFalse(R.PRICE_CFB_PROPS)
        self.assertTrue(R.APPLY_OWNER_PRICE_SCOPE)


if __name__ == "__main__":
    unittest.main()
