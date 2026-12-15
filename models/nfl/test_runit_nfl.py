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
                # Even if a replay source already carries a same-date final, the
                # prior-Eastern-day fit must not learn it after UTC rolls over.
                w.writerow(["same-day-final", 2025, "REG", 15, "2025-12-01", "20:15", "NYJ", 70, "BUF", 3,
                            "Home", 7, 7, -3, 44, "outdoors", 60, 5, "NYJQB", "BUFQB"])
            base, notes = R.r2_base_projections(str(p), BOARD["games"][:2], "2025-12-01T17:00:00Z")
            after, after_notes = R.r2_base_projections(str(p), BOARD["games"][:2], "2025-12-02T00:15:00Z")
            self.assertEqual(notes, after_notes)
            for key in base:
                for side in ("home_pts", "away_pts"):
                    self.assertEqual(base[key][side], after[key][side])
            self.assertEqual(set(base), {"NYJ@BUF", "LV@KC"})
            self.assertGreater(base["NYJ@BUF"]["home_pts"], base["NYJ@BUF"]["away_pts"])
            self.assertTrue(base["NYJ@BUF"]["source"].startswith("R2_"))
            held, hold_notes = R.r2_base_projections(
                str(p), [{"home": "BUF", "away": "NYJ", "game_id": "same-day-final",
                          "kickoff_utc": "2025-12-02T01:15:00Z"}], "2025-12-02T00:15:00Z")
            self.assertEqual(held, {})
            self.assertTrue(any("NFL_SCHEDULE_FIXTURE_UNVERIFIED" in note for note in hold_notes))
            with self.assertRaises(ValueError):
                R.r2_base_projections(str(p), BOARD["games"][:2], "2025-01-01T00:00:00Z")

    def test_create_only_outputs_and_manifest(self):
        with tempfile.TemporaryDirectory() as d:
            b, p = Path(d, "b.json"), Path(d, "p.json")
            b.write_text(json.dumps(BOARD)); p.write_text(json.dumps(BASE))
            out = Path(d, "run1")
            R.main(["--board", str(b), "--projections", str(p), "--asof-utc", "2026-11-29T17:00:00Z", "--out", str(out)])
            m = json.loads((out / "manifest.json").read_text())
            self.assertEqual(set(m["code_sha256"]), {"runit_nfl.py", "runit_ledger.py", "v22_configs.py", "nfl_game_model.py"})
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

    def test_eastern_evening_keeps_schedule_context_across_utc_midnight(self):
        rows = [(f"g{i}", 2026, i, f"2026-11-0{i}", "13:00", "PIT", f"X{i}", 20, 17, 7, 7, "outdoors", "q1", f"o{i}")
                for i in range(1, 5)]
        rows.append(("g9", 2026, 14, "2026-12-14", "20:15", "PIT", "JAX", "", "", 8, 8, "outdoors", "q2", "j1"))
        slate = [{"away": "PIT", "home": "JAX"}]
        path = self.hist(rows)
        before = R.slate_inputs_from_history(path, slate, "2026-12-14T23:59:59Z")
        after = R.slate_inputs_from_history(path, slate, "2026-12-15T00:15:00Z")
        self.assertEqual(after, before)
        self.assertEqual(after[0][0]["away_qb_new"], 1)

    def test_explicit_fixture_does_not_borrow_future_rematch_context(self):
        target = ("target", 2026, 14, "2026-12-14", "20:15", "PIT", "JAX", "", "", 8, 8, "outdoors", "PIT1", "JAX1")
        rematch = ("rematch", 2026, 15, "2026-12-21", "20:15", "PIT", "JAX", "", "", 7, 6, "closed", "PIT2", "JAX2")
        slate = [{"away": "PIT", "home": "JAX", "game_id": "target", "kickoff_utc": "2026-12-15T01:15:00Z"}]
        out, notes = R.slate_inputs_from_history(self.hist([target, rematch]), slate, "2026-12-15T00:25:00Z")
        self.assertEqual(out[0]["roof"], "outdoors")
        cases = {
            "missing": [rematch],
            "final": [target[:7] + (21, 17) + target[9:], rematch],
            "partially-scored": [target[:7] + ("", 17) + target[9:], rematch],
            "wrong-clock": [target[:4] + ("20:20",) + target[5:], rematch],
            "duplicate": [target, target, rematch],
            "conflicting-duplicate-id": [target, target[:5] + ("NYJ",) + target[6:]],
        }
        for name, rows in cases.items():
            with self.subTest(name=name):
                out, notes = R.slate_inputs_from_history(self.hist(rows), slate, "2026-12-15T00:25:00Z")
                self.assertNotIn("roof", out[0])
                self.assertIn("NFL_SCHEDULE_FIXTURE_UNVERIFIED", notes[0])

        for board, at in (
            ({"away": "PIT", "home": "JAX", "game_id": "target"}, "2026-12-15T00:25:00Z"),
            (slate[0], "2026-12-15T01:15:00Z"),
            ({"away": "PIT", "home": "JAX"}, "2026-12-15T00:25:00Z"),
        ):
            with self.subTest(board=board, at=at):
                out, notes = R.slate_inputs_from_history(self.hist([target, rematch]), [board], at)
                self.assertNotIn("roof", out[0])
                self.assertIn("NFL_SCHEDULE_FIXTURE_UNVERIFIED", notes[0])

    def test_utf8_bom_keeps_exact_id_for_both_replay_history_readers(self):
        import nfl_game_model as G

        target = "2026_14_PIT_JAX,2026,14,2026-12-14,20:15,PIT,JAX,,,8,8,dome,p1,j1,,,,"
        final = "2026_13_PIT_JAX,2026,13,2026-12-07,20:15,PIT,JAX,21,17,7,7,outdoors,p1,j1,,,,"
        header = self.COLS.rstrip("\n") + ",spread_line,total_line,temp,wind,location"
        # Each row has five optional training columns after the QB IDs.
        history_text = "\n".join((header, final + ",", target + ",", ""))
        slate = [{"away": "PIT", "home": "JAX", "game_id": "2026_14_PIT_JAX",
                  "kickoff_utc": "2026-12-15T01:15:00Z"}]
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "games.csv"
            results = []
            for encoding in ("utf-8", "utf-8-sig"):
                p.write_bytes(history_text.encode(encoding))
                out, _ = R.slate_inputs_from_history(p, slate, "2026-12-15T00:25:00Z")
                self.assertFalse(out[0].get("_schedule_context_hold"))
                self.assertEqual(out[0]["roof"], "dome")
                loaded = G.load(p)
                self.assertEqual([g["game_id"] for g in loaded], ["2026_13_PIT_JAX"])
                results.append((out, loaded))
            self.assertEqual(results[0], results[1])

    def test_board_values_win_and_unknown_game_is_noted(self):
        rows = [("g9", 2026, 14, "2026-12-14", "20:15", "PIT", "JAX", "", "", 8, 8, "dome", "q2", "j1")]
        slate = [{"away": "PIT", "home": "JAX", "away_rest": 7, "roof": "outdoors", "away_qb_new": 0},
                 {"away": "NE", "home": "BUF"}]
        out, notes = R.slate_inputs_from_history(self.hist(rows), slate, "2026-12-13T15:00:00Z")
        self.assertEqual((out[0]["away_rest"], out[0]["roof"], out[0]["away_qb_new"]), (7, "outdoors", 0))
        self.assertEqual(out[0]["home_rest"], 8)
        self.assertTrue(any("NE@BUF: no upcoming nflverse row" in n for n in notes))
