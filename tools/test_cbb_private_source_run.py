import json
import tempfile
import unittest
from datetime import datetime,timezone,timedelta
from pathlib import Path
from unittest.mock import patch
from tools.cbb_private_source_run import pack,unpack,price,sha,checked_time

class SplitSource(unittest.TestCase):
    def setUp(self):
        self.t=datetime(2026,12,13,22,0,tzinfo=timezone.utc)
        self.s=2027
        names={"ratings":"cbbd_ratings_adjusted","season_games":"cbbd_games_season","day_games":"cbbd_games_day","team_boxes":"cbbd_games_teams","espn":"espn_scoreboard"}
        self.a={k:(b"[]",{"source":v,"observed_utc":self.t.isoformat(),"bytes":2,"sha256":sha(b"[]")}) for k,v in names.items()}
    def test_round_trip(self):
        self.assertEqual(unpack(pack(self.s,self.a),self.t,self.s),self.a)
    def test_tampered_hash(self):
        j=json.loads(pack(self.s,self.a));j["sources"]["ratings"]["b64"]="e30="
        with self.assertRaisesRegex(ValueError,"SOURCE_HASH"):unpack(json.dumps(j), self.t,self.s)
    def test_age_season_future(self):
        for t,s in [(self.t+timedelta(hours=4),self.s),(self.t-timedelta(seconds=1),self.s),(self.t,self.s+1)]:
            with self.subTest(t=t,s=s),self.assertRaises(ValueError):unpack(pack(self.s,self.a),t,s)
    def test_role_and_duplicate(self):
        j=json.loads(pack(self.s,self.a));j["sources"]["ratings"]["receipt"]["source"]="espn_scoreboard"
        with self.assertRaisesRegex(ValueError,"IDENTITY"):unpack(json.dumps(j),self.t,self.s)
        with self.assertRaisesRegex(ValueError,"DUPLICATE"):unpack(b'{"kind":1,"kind":2}',self.t,self.s)
    def test_private_board_calls_canonical_build_without_ledger_or_network(self):
        with tempfile.TemporaryDirectory() as name,patch("tools.cbb_private_source_run.datetime") as clock,patch("tools.cbb_private_source_run.C.build",return_value=(1,2,3)) as build,patch("tools.cbb_private_source_run.C.render",return_value="PRIVATE") as render,patch("tools.cbb_private_source_run.C.capture_raw", side_effect=AssertionError("network")),patch("tools.cbb_private_source_run.CAP.capture_games", side_effect=AssertionError("network")):
            clock.now.return_value=self.t
            p=Path(name);b=p/"board.csv";b.write_text("sport,market\nCBB,TOTAL\n")
            self.assertEqual(price(pack(self.s,self.a),p,self.s,b,self.t.isoformat()),"PRIVATE")
            self.assertEqual(build.call_args.kwargs["board_rows"],[{"sport":"CBB","market":"TOTAL"}])
            self.assertIsNone(build.call_args.kwargs["ledger_path"])
            render.assert_called_once_with(1,2,3)
    def test_prior_final_uses_latest_joint_observation_without_truncation(self):
        from models.cbb import cbb_run_it as C
        from models.cbb.cbbd_native_score_model import eligible_prior_games

        freeze = self.t.replace(microsecond=321654)
        fixture = {"id": 91, "homeTeamId": 1, "awayTeamId": 2,
                   "startDate": "2026-12-13T18:00:00Z", "startTimeTbd": False,
                   "neutralSite": False}
        final = dict(fixture, status="final", homePoints=77, awayPoints=69)
        boxes = [{"gameId": 91, "teamId": tid, "teamStats":{"possessions":70}}
                 for tid in (1, 2)]
        batch = {"season_games":[fixture], "day_games":[final], "team_boxes":boxes}

        def build(**kwargs):
            rows, _ = C.prior_games(kwargs["games"], kwargs["boxes"],
                                    kwargs["observed_utc"], self.s)
            return rows, kwargs["ratings_receipt"], kwargs["espn_captured"]

        with tempfile.TemporaryDirectory() as name, patch("tools.cbb_private_source_run.datetime") as clock,                 patch("tools.cbb_private_source_run.C.build", side_effect=build),                 patch("tools.cbb_private_source_run.C.render", side_effect=lambda *args: args):
            clock.now.return_value = freeze
            path = Path(name)
            board = path / "board.csv"
            board.write_text("sport,market\nCBB,TOTAL\n")
            for last in batch:
                for at_freeze in (False, True):
                    with self.subTest(last=last, at_freeze=at_freeze):
                        latest = freeze if at_freeze else freeze - timedelta(seconds=1)
                        sources = dict(self.a)
                        for key, value in batch.items():
                            raw = json.dumps(value).encode()
                            observed = latest if key == last else freeze - timedelta(minutes=1)
                            sources[key] = raw, sources[key][1] | {
                                "observed_utc": observed.isoformat(), "bytes": len(raw), "sha256": sha(raw)}
                        rows, ratings, espn_at = price(pack(self.s,sources),path,self.s,board,C.stamp(freeze))
                        self.assertEqual([r["final_captured_utc"] for r in rows], [C.stamp(latest)])
                        self.assertEqual(ratings["observed_utc"], self.t.isoformat())
                        self.assertEqual(espn_at, self.t.isoformat())
                        admitted, census = eligible_prior_games(rows, season=self.s, freeze=freeze)
                        self.assertEqual(len(admitted), 0 if at_freeze else 1)
                        if at_freeze:
                            self.assertEqual(census["rejected:FUTURE_FINAL_AFTER_FREEZE"], 1)

    def _price_game_sources(self, season, day):
        sources = dict(self.a)
        for name, rows in (("season_games", season), ("day_games", day)):
            raw = json.dumps(rows).encode()
            sources[name] = raw, sources[name][1] | {"bytes": len(raw), "sha256": sha(raw)}
        with tempfile.TemporaryDirectory() as name, patch("tools.cbb_private_source_run.datetime") as clock, patch("tools.cbb_private_source_run.C.build", return_value=(1, 2, 3)) as build, patch("tools.cbb_private_source_run.C.render", return_value="PRIVATE"):
            clock.now.return_value = self.t
            path = Path(name)
            board = path / "board.csv"
            board.write_text("sport,market\nCBB,TOTAL\n")
            price(pack(self.s, sources), path, self.s, board, self.t.isoformat())
            return build.call_args.kwargs["games"]

    def test_reject_duplicate_game_id_within_either_endpoint(self):
        game = {"id": 91, "homeTeamId": 1, "awayTeamId": 2, "startDate": "2026-12-13T23:00:00Z"}
        for season, day in (([game, dict(game, id="91")], []), ([], [game, dict(game, id="91")])):
            with self.subTest(season=season, day=day), self.assertRaisesRegex(ValueError, "CBBD_GAME_ID_DUPLICATE"):
                self._price_game_sources(season, day)

    def test_only_proven_same_fixture_allows_day_precedence(self):
        game = {"id": 91, "homeTeamId": 1, "awayTeamId": 2, "startDate": "2026-12-13T23:00:00Z"}
        for change in ({"homeTeamId": 3}, {"awayTeamId": 4}, {"startDate": "2026-12-13T23:01:00Z"}, {"homeTeamId": None}):
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, "CBBD_GAME_ID_CONFLICT"):
                self._price_game_sources([game], [dict(game, **change)])
        day = dict(game, id="91", homeTeamId="1", startDate="2026-12-13T23:00:00+00:00", status="scheduled")
        self.assertEqual(self._price_game_sources([game], [day]), [day])

    def test_simulated_hosted_capture_never_receives_board(self):
        from tools.cbb_private_source_run import capture
        with tempfile.TemporaryDirectory() as name,patch("tools.cbb_private_source_run.datetime",wraps=datetime) as clock,patch.dict("tools.cbb_private_source_run.os.environ",{"CBBD_API_KEY":"not-live-synthetic-key"}),patch("tools.cbb_private_source_run.DR.capture") as ratings,patch("tools.cbb_private_source_run.CAP.capture_games") as games,patch("tools.cbb_private_source_run.C.capture_raw") as rest:
            root=Path(name)/"capture"; clock.now.return_value=self.t
            def rx(p,src):
                p.mkdir();(p/"ratings.json").write_bytes(b"[]")
                return {"receipts":[self.a["ratings"][1]|{"file":"ratings.json","state":"CAPTURED"}]}
            def gx(**kwargs):
                q=root/"day.json";q.write_bytes(b"[]")
                return {"raw_path":str(q),"sha256":sha(b"[]"),"observed_utc":self.t.isoformat()}
            def others(src,url,root,key,**kwargs):
                (root/f"{src}.raw.json").write_bytes(b"[]")
                self.assertEqual(key is None,src=="espn_scoreboard")
                self.assertEqual(set(kwargs), set() if key is None else {"get"})
                return [],next(rec for _,rec in self.a.values() if rec["source"]==src)
            ratings.side_effect=rx;games.side_effect=gx;rest.side_effect=others
            self.assertEqual(set(unpack(capture(root,self.s),self.t,self.s)),set(self.a))
            self.assertEqual(rest.call_count,3)

    def test_repeated_http_failure_never_logs_credentials_or_provider_body(self):
        from contextlib import redirect_stderr, redirect_stdout
        from io import BytesIO, StringIO
        from urllib.error import HTTPError
        from unittest.mock import mock_open

        from tools import cbb_private_source_run as src

        key = "FAKE_CBB_TEST_AUTH_MARKER"
        marker = "FAKE_CBB_TEST_PROVIDER_BODY"
        stdout, stderr = StringIO(), StringIO()
        fake_output = mock_open()
        argv = ["capture", "capture", "--season", str(self.s), "--root", "/never-written/src",
                "--out", "/never-written/out"]

        def unavailable(request, **_kwargs):
            self.assertEqual(request.get_header("Authorization"), "Bearer " + key)
            raise HTTPError(request.full_url, 503, key + " " + marker, {}, BytesIO(marker.encode()))

        with (patch.dict(src.os.environ, {"CBBD_API_KEY": key}), patch("sys.argv", argv),
              patch.object(src.os, "umask"), patch.object(Path, "mkdir"),
              patch.object(Path, "open", fake_output), patch.object(Path, "read_bytes", return_value=b"[]"),
              patch.object(src, "datetime", wraps=datetime) as clock,
              patch.object(src.DR, "capture", return_value={"receipts": [{"state": "CAPTURED", "file": "r"}]}),
              patch.object(src.CAP, "capture_games", return_value={"raw_path": "games", "sha256": sha(b"[]"),
                                                                  "observed_utc": self.t.isoformat()}),
              patch.object(src.CAP, "build_opener") as factory,
              redirect_stdout(stdout), redirect_stderr(stderr)):
            clock.now.return_value = self.t
            provider = factory.return_value.open
            provider.side_effect = unavailable
            self.assertEqual([src.main(), src.main()], [2, 2])
        self.assertEqual(provider.call_count, 2)
        fake_output().write.assert_not_called()
        self.assertEqual(stdout.getvalue(), "BLOCKED Hold\n" * 2)
        self.assertEqual(stderr.getvalue(), "")

if __name__=="__main__":
    unittest.main()


class HostedSeasonArgument(unittest.TestCase):
    def test_actions_numeric_input_reaches_capture_as_an_int(self):
        from tools import cbb_private_source_run as src
        for raw in ("2027", "2027.0"):
            with self.subTest(raw=raw), tempfile.TemporaryDirectory() as tmp, \
                    patch.object(src, "capture", return_value=b"offline-fixture") as capture:
                root, out = Path(tmp) / "sources", Path(tmp) / "bundle"
                with patch("sys.argv", ["cbb_private_source_run", "capture", "--root", str(root),
                                       "--out", str(out), "--season", raw]):
                    self.assertEqual(src.main(), 0)
                capture.assert_called_once_with(root, 2027)

    def test_fractional_season_never_reaches_capture(self):
        from tools import cbb_private_source_run as src
        with patch.object(src, "capture") as capture, patch(
            "sys.argv", ["cbb_private_source_run", "capture", "--root", "/never-created",
                         "--out", "/never-created/bundle", "--season", "2027.5"]
        ), self.assertRaises(SystemExit) as refused:
            src.main()
        self.assertEqual(refused.exception.code, 2)
        capture.assert_not_called()
