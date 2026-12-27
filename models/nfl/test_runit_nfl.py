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
    def test_direct_dated_board_identity(self):
        t = "2026-11-29T17:00:00Z"
        ko = "2026-11-29T18:00:00Z"
        g = dict(BOARD["games"][0],game_id="one",kickoff=ko,captured_at=t)
        p = dict(BOARD["props"][0],game_id="one",scheduled_start=ko,captured_at=t)
        b = dict(BOARD,games=[g],props=[p],asof_utc=t)
        R.run(b,BASE,asof_utc=t)
        for update in [dict(game_id="two"),dict(game=["BUF","NYJ"]),
                       dict(scheduled_start="2026-11-29T18:30:00Z"),dict(under=-99)]:
            with self.subTest(update=update), self.assertRaises(ValueError):
                R.run(dict(b,props=[dict(p,**update)]),BASE,asof_utc=t)
        with self.assertRaises(ValueError):
            R.run(dict(b, games=[g,g]),BASE,asof_utc=t)

    def test_board_timestamps(self):
        now = "2026-11-29T17:00:00Z"
        later = "2026-11-29T18:00:00Z"
        for change in (dict(captured_at=later),dict(kickoff=now),
                       dict(market_sources={"spread":["owner",later]})):
            g = dict(BOARD["games"][0],captured_at=now,kickoff=later)
            g.update(change)
            with self.assertRaises(ValueError):
                R.run({"games":[g]}, BASE, asof_utc=now)
        with self.assertRaises(ValueError):
            R.run(dict(BOARD,asof_utc=later),BASE,asof_utc=now)
        with self.assertRaises(ValueError):
            R.run(dict(BOARD,props=[dict(BOARD["props"][0],captured_at=later,
                                        scheduled_start=later)]),BASE,asof_utc=now)

    def run_it(self, **kw):
        return R.run(copy.deepcopy(BOARD), copy.deepcopy(BASE), **kw)

    def test_complete_denominator_and_dk_only(self):
        res = self.run_it()
        dk = [r for r in res["rows"] if not r["reject_reason"].startswith("non_DK")]
        self.assertEqual(len(dk), 12 * 2 + 1)
        fd = [r for r in res["rows"] if r["reject_reason"].startswith("non_DK_book")]
        self.assertEqual(len(fd), 1)
        self.assertTrue(all(r["approved_stake_u"] == 0 for r in res["rows"]))

    def test_props_labelled_market_scaled(self):  # audit D5, owner go Dec 19
        res = self.run_it()
        props = [r for r in res["rows"] if r.get("kind") == "prop" and r.get("model_p") is not None]
        self.assertTrue(props)
        self.assertTrue(all(r["forecast_basis"] == "MARKET_SCALED" for r in props))
        self.assertTrue(all(r.get("forecast_basis") is None for r in res["rows"] if r.get("kind") == "game"))
        for r in res["second_opinion"]:
            want = "MARKET_SCALED_UNVALIDATED" if r.get("kind") == "prop" else "MODEL_ONLY_UNVALIDATED"
            self.assertEqual(r["second_opinion_label"], want)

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
        base = copy.deepcopy(BASE)
        base["NYJ@BUF"].update(away_pts=19.5, home_pts=28.0)     # BASE leaves no eligible row, so no cluster to look at
        res = R.run(copy.deepcopy(BOARD), base)
        self.assertGreater(sum(c["size"] for c in res["clusters"].values()), 1)
        self.assertTrue(all(c["unit_cap_u"] is None for c in res["clusters"].values()))

    def test_market_first_card_and_second_opinion(self):
        res = self.run_it()
        # weight 0 on -110/-110 DK markets: market-first EV is just the vig, so no validated card
        self.assertEqual(res["config"]["card_model_weight"], 0.0)
        self.assertEqual(res["card"], [])
        full = self.run_it(config={"card_model_weight": 1.0})["card"]
        self.assertTrue(full)
        self.assertTrue(all(r["card_ev"] > 0 and not r["policy_holds"] for r in full))
        self.assertEqual([r["card_rank"] for r in full], list(range(1, len(full) + 1)))
        self.assertEqual([r["card_ev"] for r in full], sorted((r["card_ev"] for r in full), reverse=True))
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
            base, notes = R.r2_base_projections(str(p), [dict(g, neutral=False) for g in BOARD["games"][:2]],
                                                 "2025-12-01T17:00:00Z")
            self.assertEqual(set(base), {"NYJ@BUF", "LV@KC"})
            self.assertGreater(base["NYJ@BUF"]["home_pts"], base["NYJ@BUF"]["away_pts"])
            self.assertTrue(base["NYJ@BUF"]["source"].startswith("R2_"))
            with self.assertRaises(ValueError):
                R.r2_base_projections(str(p), BOARD["games"][:2], "2025-01-01T00:00:00Z")

    def test_r2_cutoff_uses_eastern_date_not_utc(self):
        """An evening-ET run (after 00:00Z) must not train on that same ET day's games."""
        import csv
        hdr = ["game_id", "season", "game_type", "week", "gameday", "gametime", "away_team", "away_score",
               "home_team", "home_score", "location", "away_rest", "home_rest", "spread_line", "total_line",
               "roof", "temp", "wind", "away_qb_id", "home_qb_id"]
        teams = ["BUF", "NYJ", "KC", "LV"]
        with tempfile.TemporaryDirectory() as d:
            p = Path(d, "h.csv")
            with open(p, "w", newline="") as f:
                w = csv.writer(f); w.writerow(hdr)
                for wk in range(1, 13):
                    for a, h in [(teams[wk % 4], teams[(wk + 1) % 4]), (teams[(wk + 2) % 4], teams[(wk + 3) % 4])]:
                        w.writerow([f"2025_{wk}_{a}_{h}", 2025, "REG", wk, f"2025-09-{wk + 6:02d}", "13:00", a, 20, h, 24,
                                    "Home", 7, 7, -3, 44, "outdoors", 60, 5, a + "QB", h + "QB"])
                # Same ET day as the evening run: a blowout that must not leak into the fit.
                w.writerow(["2025_13_NYJ_BUF", 2025, "REG", 13, "2025-12-01", "13:00", "NYJ", 0, "BUF", 70,
                            "Home", 7, 7, -3, 44, "outdoors", 60, 5, "NYJQB", "BUFQB"])
            morning, _ = R.r2_base_projections(str(p), [dict(BOARD["games"][0], neutral=False)], "2025-12-01T17:00:00Z")
            evening, _ = R.r2_base_projections(str(p), [dict(BOARD["games"][0], neutral=False)], "2025-12-02T01:00:00Z")  # 20:00 ET Dec 1
            for side in ("home_pts", "away_pts"):
                self.assertAlmostEqual(morning["NYJ@BUF"][side], evening["NYJ@BUF"][side], places=9)

    def test_create_only_outputs_and_manifest(self):
        with tempfile.TemporaryDirectory() as d:
            b, p = Path(d, "b.json"), Path(d, "p.json")
            b.write_text(json.dumps(BOARD)); p.write_text(json.dumps(BASE))
            out = Path(d, "run1")
            R.main(["--board", str(b), "--projections", str(p), "--asof-utc", "2026-11-29T17:00:00Z", "--out", str(out),
                    "--allow-undated-board"])
            m = json.loads((out / "manifest.json").read_text())
            self.assertEqual(set(m["code_sha256"]), {"runit_nfl.py", "runit_ledger.py", "v22_configs.py", "nfl_game_model.py",
                                                    "extra_markets.py"})
            self.assertEqual(len((out / "ledger.jsonl").read_text().splitlines()), m["ledger_rows"])
            self.assertEqual(m["status"], "PAPER / 0u / NON_COUNTED")
            with self.assertRaises(FileExistsError):
                R.main(["--board", str(b), "--projections", str(p), "--asof-utc", "x", "--out", str(out),
                        "--allow-undated-board"])


class RepriceKeepsBlendedEv(unittest.TestCase):
    """Audit 2026-12-26: reprice_r2 updated model_p/p_push/raw_ev but left the ledger's blended_ev stale,
    which still orders the signal re-dedup. blended_ev must be recomputed from the repriced numbers."""

    def test_blended_ev_recomputed(self):
        import runit_ledger as L
        g = {"AWY@HOM": {"away": "AWY", "home": "HOM", "spread": -3.0, "total": 44.0}}
        rows = [dict(game="AWY@HOM", market=m, selection=sel, odds=-110, model_p=0.5, p_push=0.0,
                     market_p=0.5, raw_ev=0.0, blended_ev=9.99)
                for m, sel in (("Spread", "HOM -3"), ("Spread", "AWY +3"), ("Total", "Over 44"))]
        R.reprice_r2(rows, g, {"AWY@HOM": (20.0, 24.0)})
        for r in rows:
            d, pw, pp, pk = L.dec(r["odds"]), r["model_p"], r["p_push"], r["market_p"]
            bw = L.BLEND_MODEL * pw + (1 - L.BLEND_MODEL) * pk * (1 - pp)
            self.assertAlmostEqual(r["blended_ev"], bw * (d - 1) - (1 - bw - pp), places=12)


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


class ExperimentalCbbParityCard(unittest.TestCase):
    """Owner 2026-12-12: 'CBB is the standard'. An EXPERIMENTAL card at the CBB blend weight, with the CBB
    owner price scope and lane caps in code, beside the validated weight-0 card (which is unchanged)."""
    G = {"A@H": dict(ml_a=150, ml_h=-170, h1_ml_a=210, h1_ml_h=-260)}

    def r(self, sel, market="Spread", odds=-110, model_p=0.60, market_p=0.50, game="A@H", kind="game", **kw):
        return {**dict(game=game, kind=kind, market=market, selection=sel, odds=odds, model_p=model_p,
                       market_p=market_p, p_push=0.0, status="negative_ev", policy_holds=[]), **kw}

    def test_blend_weight_ev_and_validated_card_untouched(self):
        rows = [self.r("H -3")]
        plays, _ = R.experimental_card(rows, self.G, 0.25)
        bw = 0.25 * 0.60 + 0.75 * 0.50
        self.assertAlmostEqual(plays[0]["experimental_ev"], bw * (R.L.dec(-110) - 1) - (1 - bw))
        self.assertEqual(plays[0]["experimental_label"], "EXPERIMENTAL_CBB_PARITY_UNVALIDATED")
        self.assertEqual(plays[0]["approved_stake_u"], 0)
        self.assertNotIn("card_ev", plays[0])

    def test_moneyline_band_needs_both_sides_and_price_cap(self):
        rows = [self.r("H ML", "Moneyline", -170, model_p=0.80, market_p=0.62), self.r("A 1H ML", "1H ML", 210),
                self.r("Over 44.5", "Total", 260)]
        plays, held = R.experimental_card(rows, self.G, 0.25)
        self.assertEqual([p["selection"] for p in plays], ["H ML"])
        why = {x["selection"]: w for x, w in held}
        self.assertTrue(why["A 1H ML"].startswith("OWNER_ML_BAND"))
        self.assertTrue(why["Over 44.5"].startswith("OWNER_MAX_PRICE"))

    def test_lane_caps_one_per_side_cluster_and_three_per_game(self):
        rows = [self.r("H -3", model_p=0.70), self.r("H 1H -1.5", "1H Spread", model_p=0.69),
                self.r("Under 44.5", "Total", model_p=0.68), self.r("A +3", model_p=0.67),
                self.r("J Allen 241+ Pass Yds", "Pass Yds", model_p=0.66, kind="prop")]
        plays, held = R.experimental_card(rows, self.G, 0.25)
        self.assertEqual([p["selection"] for p in plays], ["H -3", "Under 44.5", "A +3"])
        why = {x["selection"]: w for x, w in held}
        self.assertTrue(why["H 1H -1.5"].startswith("STACK_CAP_CLUSTER"))
        self.assertTrue(why["J Allen 241+ Pass Yds"].startswith("STACK_CAP_GAME"))

    def test_holds_contradictions_and_nonpositive_never_play(self):
        rows = [self.r("H -3", policy_holds=["X"]), self.r("A +3", status="filtered_contradicts_projection"),
                self.r("Over 44.5", "Total", model_p=0.40)]
        plays, _ = R.experimental_card(rows, self.G, 0.25)
        self.assertEqual(plays, [])

    def test_run_reports_both_cards(self):
        res = R.run(copy.deepcopy(BOARD), copy.deepcopy(BASE))
        self.assertEqual(res["config"]["card_model_weight"], 0.0)
        self.assertEqual(res["config"]["experimental_card_weight"], 0.25)
        self.assertIn("experimental_card", res)
        self.assertIn("experimental_withheld", res)


class SlateInputsFromHistory(unittest.TestCase):
    """R2's validated QB-change, rest and roof inputs come from the nflverse row of the upcoming game when the
    board does not carry them, instead of silently defaulting (QB change 0, rest 7, outdoors)."""
    COLS = "game_id,season,week,gameday,gametime,away_team,home_team,away_score,home_score,away_rest,home_rest,roof,away_qb_id,home_qb_id\n"

    def hist(self, rows):
        d = tempfile.mkdtemp()
        p = Path(d) / "games.csv"
        p.write_text(self.COLS + "".join(",".join(map(str, r)) + "\n" for r in rows))
        return str(p)

    def test_flags_rest_roof_and_notes(self):
        rows = [(f"g{i}", 2026, i, f"2026-11-0{i}", "13:00", "PIT", f"X{i}", 20, 17, 7, 7, "outdoors", "q1", f"o{i}")
                for i in range(1, 5)]
        rows.append(("g9", 2026, 14, "2026-12-14", "20:15", "PIT", "JAX", "", "", 8, 8, "dome", "q2", "j1"))
        slate = [{"away": "PIT", "home": "JAX"}]
        out, notes = R.slate_inputs_from_history(self.hist(rows), slate, "2026-12-13T15:00:00Z")
        g = out[0]
        self.assertEqual((g["away_qb_new"], g["home_qb_new"]), (1, 0))   # JAX has no 3-game history: no flag
        self.assertEqual((g["away_rest"], g["home_rest"], g["roof"]), (8, 8, "dome"))
        self.assertTrue(any("qb_new from nflverse listed starter" in n for n in notes))
        self.assertNotIn("away_qb_new", slate[0])            # input board is not mutated

    def test_evening_game_kept_after_utc_date_rolls_past_local_gameday(self):
        # LA@SEA 2026-12-25 20:15 ET is 2026-12-26 01:15 UTC; a 01:00 UTC asof is still pregame and the
        # upcoming row must be found (before the fix it was dropped: gameday 12-25 < UTC date 12-26).
        rows = [(f"g{i}", 2026, i, f"2026-11-0{i}", "13:00", "LA", f"X{i}", 20, 17, 7, 7, "outdoors", "q1", f"o{i}")
                for i in range(1, 5)]
        rows.append(("2026_16_LA_SEA", 2026, 16, "2026-12-25", "20:15", "LA", "SEA", "", "", 10, 10, "outdoors",
                     "q2", "s1"))
        slate = [{"away": "LA", "home": "SEA"}]
        path = self.hist(rows)
        before = R.slate_inputs_from_history(path, slate, "2026-12-25T23:00:00Z")
        after = R.slate_inputs_from_history(path, slate, "2026-12-26T01:00:00Z")
        self.assertFalse(any("no upcoming nflverse row" in n for n in after[1]), after[1])
        self.assertEqual(after, before)
        self.assertEqual((after[0][0]["away_rest"], after[0][0]["away_qb_new"]), (10, 1))

    def test_board_values_win_and_unknown_game_is_noted(self):
        rows = [("g9", 2026, 14, "2026-12-14", "20:15", "PIT", "JAX", "", "", 8, 8, "dome", "q2", "j1")]
        slate = [{"away": "PIT", "home": "JAX", "away_rest": 7, "roof": "outdoors", "away_qb_new": 0},
                 {"away": "NE", "home": "BUF"}]
        out, notes = R.slate_inputs_from_history(self.hist(rows), slate, "2026-12-13T15:00:00Z")
        self.assertEqual((out[0]["away_rest"], out[0]["roof"], out[0]["away_qb_new"]), (7, "outdoors", 0))
        self.assertEqual(out[0]["home_rest"], 8)
        self.assertTrue(any("NE@BUF: no upcoming nflverse row" in n for n in notes))


class AdversarialBoardFixes(unittest.TestCase):
    """Adversarial intake findings #14-#16, 2026-12-26 (synthetic). Proposed patch, owner review."""
    COLS = ("game_id,season,week,gameday,gametime,away_team,home_team,away_score,home_score,away_rest,home_rest,"
            "spread_line,total_line,temp,wind,roof,location,away_qb_id,home_qb_id\n")

    def hist(self, location="Home"):
        teams = ["AAA", "BBB", "CCC", "DDD"]
        rows = []
        for wk in range(1, 16):
            for i in range(2):
                h, a = teams[(wk + i) % 4], teams[(wk + i + 1 + wk % 2) % 4]
                if h == a:
                    a = teams[(teams.index(h) + 2) % 4]
                rows.append((f"g{wk}{i}", 2026, wk, f"2026-{9 + wk // 5:02d}-{1 + (wk % 5) * 5:02d}", "13:00", a, h,
                             17, 27, 7, 7, "", "", "", "", "dome", "Home", a + "qb", h + "qb"))
        rows.append(("up", 2026, 17, "2026-12-27", "13:00", "AAA", "BBB", "", "", 7, 7, "", "", "", "", "dome", location, "AAAqb", "BBBqb"))
        p = Path(tempfile.mkdtemp()) / "games.csv"
        p.write_text(self.COLS + "".join(",".join(map(str, r)) + "\n" for r in rows))
        return str(p)

    def test_undated_board_refused_with_cutoff(self):
        board = {"games": [game("NYJ", "BUF", -3.5, 44.5)]}
        with self.assertRaisesRegex(ValueError, "undated NFL board row"):
            R.validate_board_clocks(board, "2026-12-27T17:00:00Z")
        R.validate_board_clocks(board, "2026-12-27T17:00:00Z", allow_undated=True)   # legacy fixture opt-in
        R.validate_board_clocks(board, None)

    def test_neutral_site_read_from_schedule(self):
        for location, want in (("Neutral", True), ("Home", False)):
            out, notes = R.slate_inputs_from_history(self.hist(location), [{"away": "AAA", "home": "BBB"}],
                                                     "2026-12-27T17:00:00Z")
            self.assertIs(out[0]["neutral"], want)
        out, _ = R.slate_inputs_from_history(self.hist("Neutral"), [{"away": "AAA", "home": "BBB", "neutral": False}],
                                             "2026-12-27T17:00:00Z")
        self.assertIs(out[0]["neutral"], False)   # board value is kept, but disagreeing with the schedule is a hold
        self.assertIs(out[0]["schedule_venue_conflict"], True)

    def test_reversed_orientation_not_projected(self):
        h = self.hist()
        base, notes = R.r2_base_projections(h, [{"away": "BBB", "home": "AAA"}], "2026-12-27T17:00:00Z")
        self.assertNotIn("BBB@AAA", base)
        self.assertTrue(any("orientation reversed, not projected" in n for n in notes))
        base, _ = R.r2_base_projections(h, [{"away": "AAA", "home": "BBB"}], "2026-12-27T17:00:00Z")
        self.assertIn("AAA@BBB", base)


class HostileBoardInputs(unittest.TestCase):
    """Hostile pass (integration-final 2026-12-26): duplicate, malformed and conflicting board rows."""

    def rows_for(self, board, gm="NYJ@BUF"):
        res = R.run(board, copy.deepcopy(BASE))
        return res, [r for r in res["rows"] if r["game"] == gm]

    def test_exact_duplicate_game_kept_once_with_denominator(self):
        b = copy.deepcopy(BOARD); b["games"].append(game("NYJ", "BUF", -3.5, 44.5))
        res, rr = self.rows_for(b)
        self.assertEqual(sum(r.get("reject_reason") == "duplicate_offer" for r in rr), 12)
        self.assertTrue(any(r.get("model_p") is not None for r in rr))

    def test_conflicting_duplicate_game_is_held_not_first_wins(self):
        # Two DK rows for the same game with different lines: neither may be priced silently.
        b = copy.deepcopy(BOARD); b["games"].append(game("NYJ", "BUF", -7.5, 40.5))
        res, rr = self.rows_for(b)
        self.assertEqual(len(rr) - sum(r["kind"] == "prop" for r in rr), 24)  # both originals kept in the denominator
        self.assertTrue(all(r["status"] == "rejected_input" for r in rr if r["kind"] == "game"))
        self.assertTrue(all(r["reject_reason"] == "conflicting_duplicate_offer" for r in rr if r["kind"] == "game"))
        for card in (res["card"], res["experimental_card"]):
            self.assertFalse([r for r in card if r["game"] == "NYJ@BUF"])

    def test_malformed_prices_never_priced(self):
        for bad in ("-110", float("nan"), float("inf"), True, 50, None):
            with self.subTest(bad=bad):
                b = copy.deepcopy(BOARD); b["games"][0]["sp_a"] = bad
                _, rr = self.rows_for(b)
                self.assertTrue(rr)
                self.assertTrue(all(r["status"] == "rejected_input" for r in rr))


class WeatherReceipts(unittest.TestCase):
    """Pregame Open-Meteo receipts feed R2's wind/temp terms (point-in-time, board wins, roof-gated)."""

    def rep(self, cap="2026-12-27T15:00:00Z", start="2026-12-27T18:00:00Z", wind=18.0, temp=28.0, roof="OPEN"):
        return {"source_local_capture_utc": cap, "event_start_utc": start, "roof_status_owner_claim": roof,
                "source_raw_sha256": "sha256:" + "0" * 64,
                "event_hour_forecast": {"wind_speed_10m": wind, "temperature_2m": temp}}

    def run_one(self, game, rep, asof="2026-12-27T16:00:00Z"):
        return R.apply_weather_reports([game], {"BUF@NE": rep}, asof)

    def test_wrong_event_and_missing_digest(self):
        g = dict(away="BUF",home="NE",kickoff="2026-12-27T18:00:00Z")
        for rep in (self.rep(start="2026-12-28T18:00:00Z"),dict(self.rep(),source_raw_sha256=None)):
            (row,), notes = self.run_one(g,rep)
            self.assertNotIn("wind",row)
            self.assertIn("not used",notes[0])

    def test_fills_outdoor_game(self):
        (g,), notes = self.run_one({"away": "BUF", "home": "NE", "roof": "outdoors"}, self.rep())
        self.assertEqual((g["wind"], g["temp"]), (18.0, 28.0))
        self.assertIn("Open-Meteo", notes[0])

    def test_board_values_win(self):
        (g,), _ = self.run_one({"away": "BUF", "home": "NE", "wind": 5, "temp": 50}, self.rep())
        self.assertEqual((g["wind"], g["temp"]), (5, 50))

    def test_refuses_capture_after_asof_or_kickoff(self):
        for rep in (self.rep(cap="2026-12-27T16:30:00Z"), self.rep(cap="2026-12-27T18:00:00Z")):
            (g,), notes = self.run_one({"away": "BUF", "home": "NE"}, rep, asof="2026-12-27T19:00:00Z"
                                       if rep["source_local_capture_utc"].endswith("18:00:00Z") else "2026-12-27T16:00:00Z")
            self.assertNotIn("wind", g)
            self.assertIn("not used", notes[0])

    def test_roof_gate_and_bad_values(self):
        for game, rep in (({"away": "BUF", "home": "NE"}, self.rep(roof="RETRACTABLE_UNCONFIRMED")),
                          ({"away": "BUF", "home": "NE", "roof": "dome"}, self.rep()),
                          ({"away": "BUF", "home": "NE"}, self.rep(wind=float("nan"))),
                          ({"away": "BUF", "home": "NE"}, self.rep(temp=500)),
                          ({"away": "BUF", "home": "NE"}, {"event_hour_forecast": {}})):
            (g,), notes = self.run_one(game, rep)
            self.assertNotIn("wind", g)
            self.assertIn("not used", notes[0])

    def test_no_receipt_leaves_game_unchanged(self):
        (g,), notes = R.apply_weather_reports([{"away": "KC", "home": "DEN"}], {}, "2026-12-27T16:00:00Z")
        self.assertEqual(g, {"away": "KC", "home": "DEN"})
        self.assertEqual(notes, [])


class ReviewDot866(unittest.TestCase):
    """Independent review of #866 (ChatGPT "Dot") and break test round 3, 2026-12-27. Synthetic only."""
    NOW = "2026-12-27T17:00:00Z"
    KO = "2026-12-27T18:00:00Z"   # 13:00 ET, the "up" row of AdversarialBoardFixes.hist

    def hist(self, extra=(), location="Home"):
        h = AdversarialBoardFixes().hist(location)
        if extra:
            with open(h, "a") as f:
                f.write("".join(",".join(map(str, r)) + "\n" for r in extra))
        return h

    def test_strict_direct_clocks_need_capture_and_start(self):
        g = game("NYJ", "BUF", -3.5, 44.5)
        for row in (dict(g, captured_at=self.NOW),                               # capture only
                    dict(g, kickoff=self.KO),                                    # kickoff only
                    dict(g, market_sources={}),                                  # NFL-2: empty sources
                    dict(g, market_sources={}, captured_at=self.NOW),
                    dict(g, market_sources={"spread": ["owner", self.NOW]})):     # sources but no start
            with self.subTest(row=sorted(set(row) - set(g))), self.assertRaises(ValueError):
                R.validate_board_clocks({"games": [row]}, self.NOW)
        R.validate_board_clocks({"games": [dict(g, kickoff=self.KO, captured_at=self.NOW)]}, self.NOW)
        R.validate_board_clocks({"games": [dict(g, kickoff=self.KO,
                                                market_sources={"spread": ["owner", self.NOW]})]}, self.NOW)
        # the legacy opt-in keeps undated rows, and still checks every clock a row does carry
        R.validate_board_clocks({"games": [dict(g, market_sources={})]}, self.NOW, allow_undated=True)
        with self.assertRaises(ValueError):
            R.validate_board_clocks({"games": [dict(g, captured_at="2026-12-27T17:30:00Z")]}, self.NOW,
                                    allow_undated=True)

    def test_later_rematch_does_not_hide_reversed_orientation(self):   # break test round 3 NFL-1
        h = self.hist([("w18", 2026, 18, "2027-01-03", "13:00", "BBB", "AAA", "", "", 6, 10, "", "", "", "",
                        "outdoors", "Neutral", "BBBqb", "AAAqb")])
        out, notes = R.slate_inputs_from_history(h, [{"away": "BBB", "home": "AAA"}], self.NOW)
        self.assertIs(out[0].get("schedule_orientation_reversed"), True)
        self.assertNotIn("roof", out[0])
        # with the board kickoff, the week-18 game is the one meant, in its own orientation
        out, _ = R.slate_inputs_from_history(h, [{"away": "BBB", "home": "AAA", "kickoff": "2027-01-03T18:00:00Z"}],
                                             self.NOW)
        self.assertNotIn("schedule_orientation_reversed", out[0])
        self.assertEqual((out[0]["roof"], out[0]["neutral"]), ("outdoors", True))

    def test_mismatched_exact_game_id_or_start_not_filled(self):
        h = self.hist()
        for extra in (dict(game_id="2026_16_AAA_BBB"),                   # a different nflverse id
                      dict(kickoff="2026-12-27T21:25:00Z"),                          # same day, other kickoff
                      dict(scheduled_start="2026-12-28T18:00:00Z")):                 # other day
            with self.subTest(extra=extra):
                out, notes = R.slate_inputs_from_history(h, [dict({"away": "AAA", "home": "BBB"}, **extra)], self.NOW)
                self.assertIs(out[0].get("schedule_identity_mismatch"), True)
                self.assertNotIn("roof", out[0])
                base, _ = R.r2_base_projections(h, [dict({"away": "AAA", "home": "BBB"}, **extra)], self.NOW)
                self.assertNotIn("AAA@BBB", base)
        out, _ = R.slate_inputs_from_history(h, [{"away": "AAA", "home": "BBB", "kickoff": self.KO}], self.NOW)
        self.assertEqual(out[0]["roof"], "dome")
        # two same-orientation rows on the nearest date: ambiguous, not the first hit
        h2 = self.hist([("up2", 2026, 17, "2026-12-27", "16:25", "AAA", "BBB", "", "", 7, 7, "", "", "", "",
                         "outdoors", "Home", "AAAqb", "BBBqb")])
        out, _ = R.slate_inputs_from_history(h2, [{"away": "AAA", "home": "BBB"}], self.NOW)
        self.assertIs(out[0].get("schedule_identity_mismatch"), True)
        out, _ = R.slate_inputs_from_history(h2, [{"away": "AAA", "home": "BBB", "kickoff": "2026-12-27T21:25:00Z"}],
                                             self.NOW)
        self.assertEqual(out[0]["roof"], "outdoors")

    def test_caller_neutral_disagreeing_with_schedule_is_held(self):
        for location, board in (("Neutral", False), ("Home", True)):
            with self.subTest(location=location):
                h = self.hist(location=location)
                out, notes = R.slate_inputs_from_history(h, [{"away": "AAA", "home": "BBB", "neutral": board}], self.NOW)
                self.assertIs(out[0].get("schedule_venue_conflict"), True)
                base, _ = R.r2_base_projections(h, [{"away": "AAA", "home": "BBB", "neutral": board}], self.NOW)
                self.assertNotIn("AAA@BBB", base)
        out, _ = R.slate_inputs_from_history(self.hist(location="Neutral"),
                                             [{"away": "AAA", "home": "BBB", "neutral": True}], self.NOW)
        self.assertNotIn("schedule_venue_conflict", out[0])

    def test_unknown_location_is_held_not_home(self):
        for location in ("", "TBD"):
            with self.subTest(location=location):
                h = self.hist(location=location)
                out, _ = R.slate_inputs_from_history(h, [{"away": "AAA", "home": "BBB"}], self.NOW)
                self.assertIsNone(out[0].get("neutral"))
                base, notes = R.r2_base_projections(h, [{"away": "AAA", "home": "BBB"}], self.NOW)
                self.assertNotIn("AAA@BBB", base)
                self.assertTrue(any("venue unknown" in n for n in notes), notes)
        base, _ = R.r2_base_projections(self.hist(location=""), [{"away": "AAA", "home": "BBB", "neutral": False}],
                                        self.NOW)
        self.assertIn("AAA@BBB", base)   # a board-declared venue is known

