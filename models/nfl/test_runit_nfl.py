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

    def test_exposure_cap_keeps_every_row_and_caps_ranked_per_game(self):
        from unittest import mock
        with mock.patch.object(R.X, "MAX_CAP", 10 ** 6):   # uncapped reference only; production refuses > 3
            full = self.run_it(config={"ranked_rows_per_game": 10 ** 6})
        self.assertEqual(full["second_opinion_unranked_exposure_cap"], [])
        res = self.run_it(config={"ranked_rows_per_game": 1})
        key = lambda r: (r["game"], r["market"], r["selection"])
        ranked, demoted = res["second_opinion"], res["second_opinion_unranked_exposure_cap"]
        self.assertTrue(demoted, "fixture must exceed the cap")
        self.assertEqual(sorted(map(key, ranked + demoted)), sorted(map(key, full["second_opinion"])))
        games = [r["game"] for r in ranked]
        self.assertEqual(len(games), len(set(games)))
        self.assertEqual([r["second_opinion_rank"] for r in ranked], list(range(1, len(ranked) + 1)))
        ledger = {key(r) for r in res["rows"]}
        self.assertTrue(all(key(r) in ledger and r["second_opinion_exposure_cap"] == "UNRANKED_EXPOSURE_CAP" for r in demoted))
        # best-ranked row of each game survives, in the uncapped order
        first = {}
        for r in full["second_opinion"]:
            first.setdefault(r["game"], key(r))
        self.assertEqual([key(r) for r in ranked], [v for v in first.values()])

    def test_exposure_tags_are_per_list_and_match_membership(self):
        """#57 c7443642933: a row in both the validated card and the second opinion keeps one tag per list."""
        for cfgx in ({"ranked_rows_per_game": 1}, {"ranked_rows_per_game": 1, "card_model_weight": 1.0}):
            res = self.run_it(config=cfgx)
            for lst, tag in (("card", "card_exposure_cap"), ("second_opinion", "second_opinion_exposure_cap")):
                self.assertTrue(all(r[tag] == "RANKED" for r in res[lst]))
                self.assertTrue(all(r[tag] == "UNRANKED_EXPOSURE_CAP" for r in res[lst + "_unranked_exposure_cap"]))
            self.assertFalse(any("exposure_cap" in r for r in res["rows"]))  # no shared, overwritable key

    def test_invalid_exposure_cap_fails_closed(self):
        for bad in (None, 0, -1, 2.5, 4, 10 ** 6):
            with self.assertRaises(ValueError):
                self.run_it(config={"ranked_rows_per_game": bad})

    def test_exposure_cap_default_is_three(self):
        self.assertEqual(self.run_it()["config"]["ranked_rows_per_game"], 3)

    def test_market_first_card_and_second_opinion(self):
        res = self.run_it()
        # weight 0 on -110/-110 DK markets: market-first EV is just the vig, so no validated card
        self.assertEqual(res["config"]["card_model_weight"], 0.0)
        self.assertTrue(all(r["card_ev"] > 0 for r in res["card"]))
        self.assertTrue(all(r["second_opinion_label"] == "MODEL_ONLY_UNVALIDATED" for r in res["second_opinion"]))
        evs = [r["raw_ev"] for r in res["second_opinion"]]
        self.assertEqual(evs, sorted(evs, reverse=True))
        self.assertTrue(all(not r["policy_holds"] for r in res["second_opinion"]))
        sp = next(r for r in res["rows"] if r["market"] == "Spread" and r["game"] == "NYJ@BUF")
        self.assertLess(sp["card_ev"], 0)

    def test_r2_keyweighted_push_on_integer_spread(self):
        b = copy.deepcopy(BOARD)
        b["games"][0]["spread"] = -3.0
        base = {"NYJ@BUF": {"away_pts": 20.0, "home_pts": 23.0, "source": "t"}}
        r2 = R.run(b, base)
        v3 = R.run(copy.deepcopy(b), base, config={"pricing": "V3_NORMAL"})
        pick = lambda res: next(r for r in res["rows"] if r["game"] == "NYJ@BUF" and r["market"] == "Spread"
                                and r["selection"].startswith("BUF"))
        self.assertEqual(pick(r2)["pricing"], "R2_KEYWEIGHTED")
        self.assertGreater(pick(r2)["p_push"], 1.8 * pick(v3)["p_push"])
        a = pick(r2); self.assertAlmostEqual(a["model_p"] + a["p_push"] + (1 - a["model_p"] - a["p_push"]), 1.0)
        away = next(r for r in r2["rows"] if r["game"] == "NYJ@BUF" and r["market"] == "Spread"
                    and r["selection"].startswith("NYJ"))
        self.assertAlmostEqual(a["model_p"] + away["model_p"] + a["p_push"], 1.0, places=9)

    def test_r2_history_provider(self):
        import csv
        hdr = ["game_id", "season", "game_type", "week", "gameday", "gametime", "away_team", "away_score",
               "home_team", "home_score", "location", "away_rest", "home_rest", "spread_line", "total_line",
               "roof", "temp", "wind", "away_qb_id", "home_qb_id"]
        teams = ["BUF", "NYJ", "KC", "LV"]
        with tempfile.TemporaryDirectory() as d:
            p = Path(d, "h.csv")
            with open(p, "w", newline="") as f:
                w = csv.writer(f); w.writerow(hdr)
                for wk in range(1, 15):
                    for i, (a, h) in enumerate([(teams[wk % 4], teams[(wk + 1) % 4]), (teams[(wk + 2) % 4], teams[(wk + 3) % 4])]):
                        hs = 30 if h in ("BUF", "KC") else 17
                        w.writerow([f"2025_{wk}_{a}_{h}", 2025, "REG", wk, f"2025-09-{wk + 6:02d}", "13:00", a, 20, h, hs,
                                    "Home", 7, 7, -3, 44, "outdoors", 60, 5, a + "QB", h + "QB"])
            base, notes = R.r2_base_projections(str(p), BOARD["games"][:2], "2025-12-01T17:00:00Z")
            self.assertEqual(set(base), {"NYJ@BUF", "LV@KC"})
            self.assertGreater(base["NYJ@BUF"]["home_pts"], base["NYJ@BUF"]["away_pts"])
            self.assertTrue(base["NYJ@BUF"]["source"].startswith("R2_"))
            with self.assertRaises(ValueError):
                R.r2_base_projections(str(p), BOARD["games"][:2], "2025-01-01T00:00:00Z")

    def test_create_only_outputs_and_manifest(self):
        with tempfile.TemporaryDirectory() as d:
            b, p = Path(d, "b.json"), Path(d, "p.json")
            b.write_text(json.dumps(BOARD)); p.write_text(json.dumps(BASE))
            out = Path(d, "run1")
            R.main(["--board", str(b), "--projections", str(p), "--asof-utc", "2026-11-29T17:00:00Z", "--out", str(out)])
            m = json.loads((out / "manifest.json").read_text())
            self.assertEqual(set(m["code_sha256"]), {"runit_nfl.py", "runit_ledger.py", "v22_configs.py", "nfl_game_model.py", "card_exposure_cap.py"})
            self.assertEqual(len((out / "ledger.jsonl").read_text().splitlines()), m["ledger_rows"])
            self.assertEqual(m["status"], "PAPER / 0u / NON_COUNTED")
            with self.assertRaises(FileExistsError):
                R.main(["--board", str(b), "--projections", str(p), "--asof-utc", "x", "--out", str(out)])


class CrossMarketDependencyHold(unittest.TestCase):
    """A full-game SPREAD/TOTAL points-gap hold must propagate to derived markets
    in the same game (1H, ML, props), which have no points_gap of their own."""

    def rows(self, base=None):
        return R.run(copy.deepcopy(BOARD), copy.deepcopy(base or BASE))["rows"]

    def test_spread_hold_propagates_to_ml_and_1h(self):
        rows = [r for r in self.rows() if r["game"] == "LV@KC"]
        self.assertTrue(any(r["policy_holds"] for r in rows if r["market"] == "Spread"))
        for r in rows:
            if r["market"] in ("Moneyline", "1H Spread", "1H ML"):
                self.assertIn("XMARKET_DEP_HOLD:SPREAD", r["policy_holds"], r["selection"])
                self.assertFalse(r["card_eligible"])

    def test_held_game_has_no_second_opinion_leans(self):
        res = R.run(copy.deepcopy(BOARD), copy.deepcopy(BASE))
        self.assertFalse([r for r in res["second_opinion"] if r["game"] == "LV@KC"
                          and r["market"] in ("Moneyline", "1H Spread", "1H ML")])

    def test_total_hold_propagates_to_1h_total_and_props(self):
        base = copy.deepcopy(BASE)
        base["NYJ@BUF"] = {"away_pts": 30.0, "home_pts": 35.0, "source": "test", "ratings_half_present": True}
        rows = [r for r in self.rows(base) if r["game"] == "NYJ@BUF"]
        self.assertTrue(any(r["policy_holds"] for r in rows if r["market"] == "Total"))
        dep = [r for r in rows if r["market"] == "1H Total" or r["kind"] == "prop"]
        self.assertTrue(dep)
        for r in dep:
            if r.get("model_p") is not None:
                self.assertIn("XMARKET_DEP_HOLD:TOTAL", r["policy_holds"], r["selection"])

    def test_unheld_game_unaffected(self):
        rows = [r for r in self.rows() if r["game"] == "NYJ@BUF" and r.get("policy_holds")]
        self.assertFalse([h for r in rows for h in r["policy_holds"] if h.startswith("XMARKET")])

    def test_stakes_stay_zero(self):
        self.assertTrue(all(r["approved_stake_u"] == 0 for r in self.rows()))


if __name__ == "__main__":
    unittest.main(verbosity=2)
