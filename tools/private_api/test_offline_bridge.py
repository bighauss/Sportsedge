from test_endzone_dk_rows import E, p, odds, unittest, Path, sys
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "models" / "nfl"))
import runit_nfl as R

NOW = "2026-12-26T20:30:00Z"


class Bridge(unittest.TestCase):
    def board(self, props, cb=None):
        gm, _ = E.endzone_game_rows([odds()], NOW)
        rows, _ = E.endzone_rows(props, NOW)
        return E.build_board(cb or {}, gm, rows, E._t(NOW))

    def test_real_runner(self):
        b = self.board([p()])
        self.assertEqual((b["props"][0]["line"], b["props"][0]["under"]), (51, -113))
        result = R.run(b, {"CIN@IND": {"away_pts":30., "home_pts":22., "source":"test",
                                       "ratings_half_present":True}}, asof_utc=NOW)
        prop, = [x for x in result["rows"] if x["kind"] == "prop"]
        self.assertIsNotNone(prop["model_p"])
        self.assertEqual(prop["game"], "CIN@IND")

    def test_push_or_wrong_game(self):
        b = self.board([p(line=50), dict(p(), game_id="other")])
        self.assertEqual(len(b["skipped_props"]), 2)
        self.assertFalse(b["props"])

    def test_partial_owner(self):
        g = E.endzone_game_rows([odds()], NOW)[0][0]
        for k in ("ml_a", "ml_h", "source"):
            del g[k]
        g["spread"] = 8.5
        b = self.board([], {"games":[g]})
        self.assertEqual(len(b["game_diffs"]), 1)
        self.assertEqual(b["games"][0]["ml_a"], -436)
        del g["sp_h"]
        with self.assertRaises(ValueError):
            self.board([], {"games":[g]})

    def test_invalid_prices_and_time(self):
        self.assertFalse(E.endzone_rows([p(o=110.5), p(name=" ")], NOW)[0])
        self.assertFalse(E.endzone_rows([p()], "2026-12-26T22:00:00Z")[0])

    def test_latest_game(self):
        games, _ = E.endzone_game_rows([odds(cap=NOW, sh=8, sa=-8), odds()], NOW)
        self.assertEqual([g["spread"] for g in games], [8])

    def test_cli_private_outputs(self):
        import tempfile, json
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d/"prices").write_text(json.dumps(odds()))
            (d/"players").write_text(json.dumps({"props":[p()]}))
            args = ["--endzone", str(d/"players"), "--endzone-odds", str(d/"prices"),
                    "--asof-utc", NOW, "--out", str(d/"rows"), "--board-out", str(d/"board")]
            E.main(args)
            self.assertEqual(json.loads((d/"board").read_text())["props"][0]["line"], 51)
            self.assertEqual((d/"rows").stat().st_mode & 0o077, 0)
            with self.assertRaises(ValueError):
                E.main(args)

    def test_owner_time_and_book(self):
        row = E.endzone_rows([p()], NOW)[0][0]
        for bad in [dict(row, book="FD"), dict(row, captured_at="2026-12-26T21:00:00Z")]:
            with self.assertRaises(ValueError):
                E.validate_owner(bad, E._t(NOW), "scheduled_start")

    def test_never_fall_back_to_closing(self):
        g = odds()
        book = g["data"]["books"][0]
        book["closing"] = book.pop("latest")
        rows, refused = E.endzone_game_rows([g], NOW)
        self.assertFalse(rows)
        self.assertEqual(len(refused), 1)

    def test_diff_includes_game(self):
        import tempfile, json
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            g = E.endzone_game_rows([odds()], NOW)[0][0]
            del g["source"]
            g["spread"] = 8.5
            (d/"cap").write_text(json.dumps({"games":[g]}))
            (d/"ez").write_text(json.dumps(odds()))
            E.main(["--endzone-odds", str(d/"ez"), "--capture-board", str(d/"cap"),
                    "--out", str(d/"rows"), "--compare-out", str(d/"diff"), "--asof-utc", NOW])
            self.assertEqual(json.loads((d/"diff").read_text())["game_diffs"][0][1], "spread")

    def test_conflicting_simultaneous_quotes(self):
        for quotes in ([p(), p(line=51.5)], [p(line=51.5), p()]):
            rows, refused = E.endzone_rows(quotes, NOW)
            self.assertFalse(rows)
            self.assertTrue(refused)
        rows, refused = E.endzone_game_rows([odds(), odds(sh=8,sa=-8)], NOW)
        self.assertFalse(rows)
        self.assertTrue(refused)

    def test_multi_book_duplicate_and_bad_grid(self):
        g = odds()
        g["data"]["books"] *= 2
        self.assertFalse(E.endzone_game_rows([g], NOW)[0])
        self.assertFalse(E.endzone_rows([p(line=True),p(line=1.25)], NOW)[0])

    def test_owner_id_mismatch(self):
        rows, _ = E.endzone_rows([p()], NOW)
        with self.assertRaises(ValueError):
            E.merge([dict(rows[0], gsis_id="different")], rows)

    def test_all_supported_over_milestones_use_both_prices(self):
        props = [p(mk="player_"+market, line=line)
                 for market,line in (("pass_yds",210.5),("rush_yds",44.5),("reception_yds",48.5),
                                     ("receptions",4.5),("pass_tds",1.5))]
        b = self.board(props)
        result = R.run(b, {"CIN@IND":{"away_pts":30., "home_pts":22., "source":"test",
                                      "ratings_half_present":True}}, asof_utc=NOW)
        offers = [x for x in result["rows"] if x["kind"] == "prop"]
        self.assertEqual(len(offers),5)
        self.assertEqual({r["line"] for r in offers},{211,45,49,5,2})
        for r in offers:
            self.assertEqual(r["vig_basis"], "two_sided_novig")
            self.assertIsNotNone(r["model_p"])

    def test_unmapped_runner_markets_are_accounted_for(self):
        raw = [p(mk=market, line=1.5) for market in E.MARKET]
        b = self.board(raw)
        self.assertEqual(len(b["props"])+len(b["skipped_props"]),len(raw))
        self.assertEqual(len(b["props"]),5)

class OwnerCaptureStamps(unittest.TestCase):
    """Owner captures carry one capture time per file (screenshot clock / Muse stamp), not per row."""
    def setUp(self):
        import tempfile, json
        self.json = json
        self.d = Path(tempfile.mkdtemp())
        (self.d / "ez").write_text(json.dumps({"data": {"props": [p("A")]}}))
        (self.d / "odds").write_text(json.dumps(odds()))

    def test_unstamped_capture_is_a_clear_refusal_not_a_crash(self):
        (self.d / "cap").write_text(self.json.dumps([{"player": "A", "market": "reception_yds", "line": 49.5,
                                                      "over": -115, "under": -105}]))
        with self.assertRaisesRegex(ValueError, "missing captured_at"):
            E.main(["--endzone", str(self.d / "ez"), "--capture", str(self.d / "cap"),
                    "--asof-utc", NOW, "--out", str(self.d / "o")])

    def test_captured_utc_stamps_rows_and_takes_start_from_endzone(self):
        (self.d / "cap").write_text(self.json.dumps([{"player": "A", "market": "reception_yds", "line": 49.5,
                                                      "over": -115, "under": -105}]))
        E.main(["--endzone", str(self.d / "ez"), "--capture", str(self.d / "cap"), "--captured-utc",
                "2026-12-26T20:00:00Z", "--asof-utc", NOW, "--out", str(self.d / "o"), "--compare-out", str(self.d / "c")])
        rows = self.json.loads((self.d / "o").read_text())["rows"]
        self.assertEqual([(r["source"], r["line"], r["game_id"]) for r in rows],
                         [("owner_capture", 49.5, "2026_16_CIN_IND")])
        self.assertEqual(self.json.loads((self.d / "c").read_text())["differ"], 1)

    def test_capture_after_asof_or_unmatched_is_refused(self):
        (self.d / "cap").write_text(self.json.dumps([{"player": "A", "market": "reception_yds", "line": 49.5,
                                                      "over": -115, "under": -105}]))
        with self.assertRaises(ValueError):
            E.main(["--endzone", str(self.d / "ez"), "--capture", str(self.d / "cap"), "--captured-utc",
                    "2026-12-26T20:45:00Z", "--asof-utc", NOW, "--out", str(self.d / "o")])
        (self.d / "cap2").write_text(self.json.dumps([{"player": "Nobody", "market": "reception_yds", "line": 9.5,
                                                       "over": -115, "under": -105}]))
        with self.assertRaisesRegex(ValueError, "missing captured_at or scheduled_start"):
            E.main(["--endzone", str(self.d / "ez"), "--capture", str(self.d / "cap2"), "--captured-utc",
                    "2026-12-26T20:00:00Z", "--asof-utc", NOW, "--out", str(self.d / "o2")])

    def test_screenshot_board_game_is_stamped_and_wins(self):
        (self.d / "cb").write_text(self.json.dumps({"games": [{"book": "DK", "away": "CIN", "home": "IND", "spread": 9.0,
                                                               "sp_a": -110, "sp_h": -110}]}))
        E.main(["--endzone-odds", str(self.d / "odds"), "--capture-board", str(self.d / "cb"), "--captured-utc",
                "2026-12-26T20:00:00Z", "--asof-utc", NOW, "--out", str(self.d / "o"), "--board-out", str(self.d / "b")])
        g, = self.json.loads((self.d / "b").read_text())["games"]
        self.assertEqual((g["spread"], g["market_sources"]["spread"][0], g["ml_a"]), (9.0, "owner_capture", -436))

    def test_no_first_match_when_player_has_two_games(self):
        ez, _ = E.endzone_rows([p(), dict(p(), game_id="other")], NOW)
        owner = {"player":"A", "market":"reception_yds"}
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            E.stamp_owner([owner], ez, NOW, "scheduled_start", E._provider_rows)


class BoardIdentity(unittest.TestCase):
    def test_existing_prop_must_match_board(self):
        games, _ = E.endzone_game_rows([odds()],NOW)
        prop = dict(book="DK",game=["CIN","IND"],player="A",file="8.03.35",odds=-110,
                    line=51,captured_at=NOW,scheduled_start=games[0]["kickoff"])
        for change in (dict(game_id="another"),dict(scheduled_start="2026-12-27T00:00:00Z"),
                       dict(game=["IND","CIN"]),dict(under=-99)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                E.build_board({"props":[dict(prop,**change)]},games,[],E._t(NOW))
        self.assertTrue(E.build_board({"props":[prop]},games,[],E._t(NOW))["props"])


class ExtraClock(unittest.TestCase):
    def test_extra_market_inherits_verified_start(self):
        import json, tempfile
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d/"odds").write_text(json.dumps(odds()))
            item = dict(game="CIN@IND", book="DK", market="Alt Total", line=51.5, over=-110, under=-110)
            args = ["--capture-board",str(d/"cb"),"--endzone-odds",str(d/"odds"),
                    "--asof-utc",NOW,"--captured-utc",NOW,"--out",str(d/"r"),"--board-out",str(d/"b")]
            for bad in (dict(item,game="IND@CIN"),dict(item,captured_at="2026-12-26T20:45:00Z")):
                (d/"cb").write_text(json.dumps({"extra":[bad]}))
                with self.assertRaises(ValueError):
                    E.main(args)
            (d/"cb").write_text(json.dumps({"extra":[item]}))
            E.main(args)
            board = json.loads((d/"b").read_text())
            self.assertEqual(board["extra"][0]["kickoff"],board["games"][0]["kickoff"])
            R.validate_board_clocks(board,NOW)
            with self.assertRaises(ValueError):
                R.validate_board_clocks(board,"2026-12-26T20:45:00Z")
