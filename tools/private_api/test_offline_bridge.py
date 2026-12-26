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
