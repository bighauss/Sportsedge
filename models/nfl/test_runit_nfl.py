import copy, json, os, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import runit_nfl as R


def game(away, home, spread, total, book="DK"):
    return dict(book=book, away=away, home=home, spread=spread, sp_a=-110, sp_h=-110,
                total=total, o=-110, u=-110, ml_a=150, ml_h=-170,
                h1_spread=spread / 2, h1_a=-110, h1_h=-110, h1_total=total / 2,
                h1_o=-110, h1_u=-110, h1_ml_a=140, h1_ml_h=-160)


BOARD = {"games": [game("NYJ", "BUF", -3.5, 44.5), game("LV", "KC", -2.5, 46.5),
                   game("SEA", "LAR", -1.5, 47.5, book="FD")],
         "props": [dict(book="DK", file="8.03.30", game=["Jets", "Bills"], player="J Allen", line=240.5, odds=-115)],
         "abbr": {"Jets": "NYJ", "Bills": "BUF"}}
BASE = {"NYJ@BUF": {"away_pts": 19.0, "home_pts": 24.0, "source": "test", "ratings_half_present": True},
        # KC projected by 12: 9.5 pts off a -2.5 line -> NFL 6-pt hold on spreads
        "LV@KC": {"away_pts": 17.0, "home_pts": 29.0, "source": "test", "ratings_half_present": True}}


class Runner(unittest.TestCase):
    def run_it(self, **kw):
        return R.run(copy.deepcopy(BOARD), copy.deepcopy(BASE), **kw)

    def test_complete_denominator_and_dk_only(self):
        res = self.run_it()
        dk = [r for r in res["rows"] if not r["reject_reason"].startswith("non_DK")]
        self.assertEqual(len(dk), 12 * 2 + 1)
        fd = [r for r in res["rows"] if r["reject_reason"].startswith("non_DK_book")]
        self.assertEqual(len(fd), 1)
        self.assertTrue(all(r["approved_stake_u"] == 0 for r in res["rows"]))

    def test_forecast_independent_of_market_prices(self):
        a = self.run_it()["forecast_audit"]["final"]
        b2 = copy.deepcopy(BOARD)
        for g in b2["games"]:
            g["spread"], g["ml_h"], g["total"] = -14.5, -900, 60.5
        b = R.run(b2, copy.deepcopy(BASE))["forecast_audit"]["final"]
        self.assertEqual(a, b)

    def test_adjustment_changes_projection_and_prices(self):
        before = self.run_it()
        adj = [{"game": "NYJ@BUF", "side": "home", "points": -4.0, "source": "qb_injury_feed", "reason": "QB OUT"}]
        after = self.run_it(adjustments=adj)
        self.assertEqual(after["forecast_audit"]["final"]["NYJ@BUF"]["margin_home"], 1.0)
        pick = lambda res: next(r for r in res["rows"] if r["game"] == "NYJ@BUF" and r["market"] == "Spread"
                                and r["selection"].startswith("BUF"))["model_p"]
        self.assertLess(pick(after), pick(before))
        self.assertEqual(len(after["forecast_audit"]["applied"]), 1)

    def test_bad_adjustment_rejected_not_applied(self):
        res = self.run_it(adjustments=[{"game": "NYJ@BUF", "side": "home", "points": float("nan"),
                                        "source": "x", "reason": "y"}])
        self.assertEqual(res["forecast_audit"]["applied"], [])
        self.assertEqual(res["forecast_audit"]["final"]["NYJ@BUF"]["margin_home"], 5.0)

    def test_provider_failure_never_blocks(self):
        def broken(_games):
            raise RuntimeError("feed down")
        res = self.run_it(providers=[broken])
        self.assertTrue(any("unavailable" in n for n in res["forecast_audit"]["notes"]))
        self.assertEqual(len([r for r in res["rows"] if r["game"] == "NYJ@BUF"]), 13)

    def test_provider_adjustments_flow_through(self):
        def feed(games):
            return [{"game": "NYJ@BUF", "side": "away", "points": 3.0, "source": "feed", "reason": "test"}]
        res = self.run_it(providers=[feed])
        self.assertEqual(res["forecast_audit"]["final"]["NYJ@BUF"]["away_pts"], 22.0)

    def test_nfl_6pt_hold_on_spreads_not_ml(self):
        rows = [r for r in self.run_it()["rows"] if r["game"] == "LV@KC" and r.get("policy")]
        sp = [r for r in rows if r["market"] == "Spread"]
        ml = [r for r in rows if r["market"] == "Moneyline"]
        self.assertTrue(all("NFL_GAP_HOLD_GT_6PTS" in r["policy"]["nfl"]["holds"] for r in sp))
        self.assertTrue(all("NFL_GAP_HOLD_GT_6PTS" not in r["policy"]["nfl"]["holds"] for r in ml))
        self.assertTrue(all(not r["card_eligible"] for r in sp))

    def test_policies_recorded_separately(self):
        r = next(r for r in self.run_it()["rows"] if r.get("policy"))
        self.assertEqual(r["policy"]["general"]["policy_id"], "GENERAL_V22_20261115")
        self.assertEqual(r["policy"]["nfl"]["policy_id"], "NFL_V22_20261123")
        self.assertEqual(r["policy"]["nfl"]["independence"], "MARKET_ANCHORED")

    def test_no_game_cap(self):
        with self.assertRaises(ValueError):
            self.run_it(config={"game_cap_u": 2})
        res = self.run_it()
        self.assertTrue(all(c["unit_cap_u"] is None for c in res["clusters"].values()))

    def test_card_ranked_by_blended_ev(self):
        card = self.run_it()["card"]
        evs = [r["blended_ev"] for r in card]
        self.assertEqual(evs, sorted(evs, reverse=True))
        self.assertTrue(all(not r["policy_holds"] for r in card))

    def test_create_only_outputs_and_manifest(self):
        with tempfile.TemporaryDirectory() as d:
            b, p = Path(d, "b.json"), Path(d, "p.json")
            b.write_text(json.dumps(BOARD)); p.write_text(json.dumps(BASE))
            out = Path(d, "run1")
            R.main(["--board", str(b), "--projections", str(p), "--asof-utc", "2026-11-29T17:00:00Z", "--out", str(out)])
            m = json.loads((out / "manifest.json").read_text())
            self.assertEqual(set(m["code_sha256"]), {"runit_nfl.py", "runit_ledger.py", "v22_configs.py"})
            self.assertEqual(len((out / "ledger.jsonl").read_text().splitlines()), m["ledger_rows"])
            self.assertEqual(m["status"], "PAPER / 0u / NON_COUNTED")
            with self.assertRaises(FileExistsError):
                R.main(["--board", str(b), "--projections", str(p), "--asof-utc", "x", "--out", str(out)])


if __name__ == "__main__":
    unittest.main(verbosity=2)
