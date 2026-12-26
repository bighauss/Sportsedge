"""Owner scope (Dec 12 2026): CFB props and alts are not priced; moneylines only -179..+199; no play past +250."""
import datetime as dt, os, sys, unittest
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import cfb_run_it as R  # noqa: E402
from test_cfb_run_it import INTAKE, fixture  # noqa: E402


def go(intake=INTAKE):
    cap = fixture()
    return R.run(intake, cap, dt.datetime.fromisoformat("2026-11-21T15:00:00+00:00"), lambda *_: cap["_weather"])


class CfbOwnerScope(unittest.TestCase):
    def test_props_not_refused_under_superseded_owner_rule(self):
        # Owner-side update under Ruling B (Dec 15 2026): the Dec 12
        # OWNER_RULE_NO_CFB_PROPS refusal was superseded by the Dec 13/14
        # all-markets restoration. Props are no longer refused by that rule;
        # a one-sided prop still never reaches the card (no no-vig pair) and
        # travels the coverage path with its own named reason.
        # RECONSTRUCTED locally; not the original reviewed commit.
        card, _, wh, _ = go()
        self.assertFalse([r for r in card if r["market"].startswith("Prop")])
        self.assertFalse(any(R.NO_PROPS_REASON in why for _, why in wh))
        self.assertIn(("UCLA @ Michigan", "prop Nobody Here rush_yds: player identity not unique in CFBD"), wh)

    def test_out_of_band_ml_quote_priced_under_ruling_b(self):
        # Owner-side update under Ruling B (Dec 15 2026): the Dec 12 ML band
        # (-179..+199) fell with the all-markets restoration, so the fixture's
        # -180/+150 quote is priced whole and no OWNER_ML_BAND refusal appears.
        # (Discovered during the Ruling B execution run: this test asserted the
        # same superseded band as the props test asserted the superseded
        # no-props rule; the 178/1 projection did not account for it.)
        # RECONSTRUCTED locally; not the original reviewed commit.
        card, _, wh, _ = go()       # fixture ML: Michigan +150 / UCLA -180
        self.assertEqual([r["odds"] for r in card if r["market"] == "ML"], [150])
        self.assertFalse(any("OWNER_ML_BAND" in why for _, why in wh))

    def test_in_band_ml_kept_and_long_tt_refused(self):
        kept, refused = R.apply_owner_price_scope(
            [{"gameId": 1, "market": "ML", "game": "g", "odds": 150},
             {"gameId": 1, "market": "ML", "game": "g", "odds": -170},
             {"gameId": 1, "market": "Michigan TT", "game": "g", "odds": 260},
             {"gameId": 1, "market": "Michigan TT", "game": "g", "odds": -350}])
        self.assertEqual([r["odds"] for r in kept], [150, -170])
        self.assertEqual([why.split(": ")[:2] for _, why in refused], [["Michigan TT", "OWNER_MAX_PRICE"]])

    def test_tennessee_no_longer_excluded(self):
        # Owner ruling Dec 19 2026: "It's not on my do not price list" -> Tennessee is priced.
        card, projs, wh, _ = go()       # fixture: LSU @ Tennessee (intake spells it "Tenness ee")
        self.assertNotIn(("LSU @ Tenness ee", R.OS.EXCLUSION_REASON), wh)
        self.assertIn("Tennessee", [p["home"] for p in projs])

    def test_illinois_team_excluded_in_runner_path(self):
        self.assertTrue(R.OS.excluded("Illinois") and R.OS.excluded("Northwestern"))
        self.assertFalse(R.OS.excluded("Tennessee"))

    def test_defaults(self):
        self.assertFalse(R.PRICE_CFB_PROPS)
        self.assertTrue(R.APPLY_OWNER_PRICE_SCOPE)


if __name__ == "__main__":
    unittest.main()
