"""Dec 30, 2026: CBBD schedule as the venue-registry source. Offline; saved fixtures only."""
import copy
import csv
import gzip
import hashlib
import json
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parents[1]))
import cbb_run_it as R
from sportsedge.validation.cbb_venue_registry import verify_cbb_venue

FX = HERE / "testdata" / "cbbd_venue_20261230"
NOW = datetime.fromisoformat("2026-12-30T14:00:00+00:00")
OBS = "2026-12-30T13:30:00Z"
THOMAS = "378320"


def sha(b):
    return hashlib.sha256(b).hexdigest()


def read_csv(p):
    with open(p, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def load():
    today = json.loads((FX / "games.json").read_bytes())
    hist = json.loads(gzip.decompress((FX / "history.json.gz").read_bytes()))
    return today, hist["games"], hist["boxes"]


def enc(x):
    return json.dumps(x, separators=(",", ":")).encode()


def run(work, today=None, source="cbbd", **over):
    base, hist, boxes = load()
    games = (base if today is None else today) + hist
    raw = enc(games)
    espn = (FX / "espn_venue.json").read_bytes()
    args = dict(work=work, season=2027, now_utc=NOW, games=games, boxes=boxes, observed_utc=OBS,
                ratings_body=(FX / "ratings.json").read_bytes(),
                ratings_receipt=json.loads((FX / "receipt.json").read_text()),
                espn=None, espn_sha=None, espn_captured=None,
                board_rows=[], board_captured_utc="2026-12-30T03:10:26Z")
    if source == "cbbd":
        args.update(venue_source="cbbd", games_sha=sha(raw), games_captured=OBS)
    else:
        args.update(espn=json.loads(espn), espn_sha=sha(espn), espn_captured=OBS)
        if source == "espn":
            args["venue_source"] = "espn"
    args.update(over)
    return R.build(**args)


def outputs(work):
    work = Path(work)
    return {n: (work / n).read_bytes() for n in ("slate.csv", "registry.csv")}


class Dec30Acceptance(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.work = Path(cls.tmp.name) / "cbbd"
        cls.card, cls.names, cls.extra = run(cls.work)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_fixture_hashes(self):
        meta = json.loads((FX / "manifest.json").read_text())
        self.assertEqual(meta["original_cbbd_games_sha256"],
                         "d327e57e8e66b34fcd0ae8e38bbf9d89eb3a9069616f1fc2b98d4fe6a54f8234")
        for name, digest in meta["files"].items():
            self.assertEqual(sha((FX / name).read_bytes()), digest, name)

    def test_cbbd_alone_verifies_51_of_51(self):
        slate = read_csv(self.work / "slate.csv")
        reg = read_csv(self.work / "registry.csv")
        self.assertEqual(len(slate), 51)
        self.assertEqual(len(reg), 51)
        self.assertEqual({r["game_id"] for r in reg}, {r["game_id"] for r in slate})
        self.assertEqual({r["source"] for r in reg}, {"CBBD"})
        self.assertEqual(self.extra["registry_unmatched"], [])
        for r, s in zip(sorted(reg, key=lambda x: x["game_id"]), sorted(slate, key=lambda x: x["game_id"])):
            neutral = verify_cbb_venue(str(self.work / "slate.csv"), str(self.work / "registry.csv"),
                                       r["game_id"], NOW)
            self.assertEqual(neutral, s["neutral"] == "1")
            self.assertEqual(r["tipoff_utc"], s["tipoff_utc"])

    def test_thomas_ga_verified_then_unmapped(self):
        self.assertEqual(self.names[THOMAS][:2], ("Thomas (GA)", "Florida A&M"))
        reg = {r["game_id"]: r for r in read_csv(self.work / "registry.csv")}
        self.assertEqual(reg[THOMAS]["source"], "CBBD")
        self.assertEqual(reg[THOMAS]["neutral"], "0")
        self.assertIs(verify_cbb_venue(str(self.work / "slate.csv"), str(self.work / "registry.csv"),
                                       THOMAS, NOW), False)
        row = next(r for r in self.card["rows"] if r["game_id"] == THOMAS)
        self.assertEqual(row["status"], "PASS")
        self.assertEqual(row["pass_reason"], "UNMAPPED_CBBD_TEAM_ID")
        self.assertIsNone(row["projection"])

    def test_projected_stays_43_and_matches_espn_projections(self):
        projected = {r["game_id"]: r["projection"] for r in self.card["rows"] if r["status"] == "PROJECTED"}
        self.assertEqual(len(projected), 43)
        with tempfile.TemporaryDirectory() as d:
            espn_card, _, _ = run(d, source="default")
        self.assertEqual(projected, {r["game_id"]: r["projection"] for r in espn_card["rows"]
                                     if r["status"] == "PROJECTED"})
        held = next(r for r in espn_card["rows"] if r["game_id"] == THOMAS)
        self.assertEqual(held["pass_reason"], "NEUTRAL_SITE_UNVERIFIED:CBB_VENUE_REGISTRY_MISSING_OR_DUPLICATE")

    def test_default_espn_path_byte_identical(self):
        # Golden digests were produced by main fe7286bc on this same fixture.
        with tempfile.TemporaryDirectory() as d:
            w = Path(d)
            card, _, extra = run(w, source="default")
            digest = {n: sha(b) for n, b in outputs(w).items()}
            digest["card"] = sha(json.dumps(card, sort_keys=True, separators=(",", ":")).encode())
            self.assertEqual(len(read_csv(w / "registry.csv")), 50)
            self.assertEqual([tuple(x) for x in extra["registry_unmatched"]],
                             [(THOMAS, "ESPN event not uniquely matched")])
            self.assertEqual(digest, ESPN_GOLDEN)
            card2, _, _ = run(w / "explicit", source="espn")
            self.assertEqual(outputs(w), outputs(w / "explicit"))
            self.assertEqual(json.dumps(card, sort_keys=True), json.dumps(card2, sort_keys=True))


# BEGIN GOLDEN
ESPN_GOLDEN = {
    "slate.csv": "300f2e9a4474fa55ecf2e275d515f4a04c237cdca5ff74fd127c3ccdca351b4e",
    "registry.csv": "a66cca4be85f7f5a901a68c09b8d741f32593ef94252e36b3adb3d98ec830657",
    "card": "5f0b5ea07db1e574a1a4a64ddb80274454124b37d7402c93d950746f3f63cffb"
}
# END GOLDEN


class FailClosed(unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.today = json.loads((FX / "games.json").read_bytes())
        self.slate = R.slate(self.today, NOW.astimezone(R.CT).date(), NOW, 2027)
        self.gid = self.slate[0]["game_id"]

    def game(self, rows=None):
        return next(g for g in (self.today if rows is None else rows) if str(g["id"]) == self.gid)

    def assert_held(self, games, reason=None, slate=None):
        rows, miss = R.registry_cbbd(self.slate if slate is None else slate, games, "a" * 64, OBS)
        self.assertNotIn(self.gid, [r["game_id"] for r in rows])
        held = [why for gid, why in miss if gid == self.gid]
        self.assertTrue(held)
        if reason:
            self.assertIn(reason, held[0])
        return rows

    def test_missing_row_and_whole_capture(self):
        rows = self.assert_held([g for g in self.today if str(g["id"]) != self.gid], "missing or duplicated")
        self.assertEqual(len(rows), 50)
        for bad in ([], None, {}):
            with self.subTest(capture=bad):
                rows, miss = R.registry_cbbd(self.slate, bad, "a" * 64, OBS)
                self.assertEqual(rows, [])
                self.assertEqual(len(miss), 51)

    def test_duplicate_rows(self):
        for change in ({}, {"neutralSite": True}):
            with self.subTest(change=change):
                dup = dict(self.game(), **change)
                rows = self.assert_held(self.today + [dup], "missing or duplicated")
                self.assertEqual(len(rows), 50)
        self.assert_held(self.today, "duplicated on slate", slate=self.slate + [dict(self.slate[0])])

    def test_missing_or_nonboolean_neutral_flag(self):
        for value in (None, "false", "0", 0, 1):
            with self.subTest(value=value):
                rows = copy.deepcopy(self.today)
                self.game(rows)["neutralSite"] = value
                self.assert_held(rows, "missing or not boolean")
        rows = copy.deepcopy(self.today)
        del self.game(rows)["neutralSite"]
        self.assert_held(rows, "missing or not boolean")

    def test_contradictory_rows(self):
        g = self.game()
        cases = [
            ({"neutralSite": not g["neutralSite"]}, "disagrees with slate"),
            ({"homeTeamId": g["awayTeamId"], "awayTeamId": g["homeTeamId"],
              "homeTeam": g["awayTeam"], "awayTeam": g["homeTeam"]}, "teams disagree"),
            ({"homeTeamId": None}, "teams disagree"),
            ({"homeTeam": None}, "teams disagree"),
            ({"awayTeam": g["awayTeam"] + " State"}, "teams disagree"),
            ({"startDate": "2026-12-30T23:59:00Z"}, "tip disagrees"),
            ({"startDate": None}, "tip disagrees"),
            ({"startTimeTbd": True}, "tip disagrees"),
            ({"venue": None}, "venue missing"),
            ({"venue": "  "}, "venue missing"),
        ]
        for change, reason in cases:
            with self.subTest(change=change):
                rows = copy.deepcopy(self.today)
                self.game(rows).update(change)
                out = self.assert_held(rows, reason)
                self.assertEqual(len(out), 50)

    def test_neutral_site_keeps_explicit_flag(self):
        rows = copy.deepcopy(self.today)
        self.game(rows)["neutralSite"] = True
        slate = R.slate(rows, NOW.astimezone(R.CT).date(), NOW, 2027)
        out, miss = R.registry_cbbd(slate, rows, "a" * 64, OBS)
        self.assertEqual(miss, [])
        self.assertEqual(next(r for r in out if r["game_id"] == self.gid)["neutral"], "1")

    def test_held_game_reaches_card_as_unverified_without_espn_fallback(self):
        espn = (FX / "espn_venue.json").read_bytes()
        with tempfile.TemporaryDirectory() as d:
            card, _, extra = run(d, venue_games=[g for g in self.today if str(g["id"]) != self.gid],
                                 espn=json.loads(espn), espn_sha=sha(espn), espn_captured=OBS)
            row = next(r for r in card["rows"] if r["game_id"] == self.gid)
            self.assertEqual(row["status"], "PASS")
            self.assertEqual(row["pass_reason"], "NEUTRAL_SITE_UNVERIFIED:CBB_VENUE_REGISTRY_MISSING_OR_DUPLICATE")

            # The separate source capture says the opposite of the slate.
            rows = copy.deepcopy(self.today)
            self.game(rows)["neutralSite"] = True
            card, _, _ = run(Path(d) / "contra", venue_games=rows)
            row = next(r for r in card["rows"] if r["game_id"] == self.gid)
            self.assertEqual(row["pass_reason"], "NEUTRAL_SITE_UNVERIFIED:CBB_VENUE_REGISTRY_MISSING_OR_DUPLICATE")

    def test_gate_rejects_bad_hash_and_late_capture(self):
        with tempfile.TemporaryDirectory() as d:
            for i, (over, reason) in enumerate([
                ({"games_sha": "fake"}, "CBB_VENUE_DECLARED_SOURCE_SHA_INVALID"),
                ({"games_captured": "2026-12-30T14:00:01Z"}, "CBB_VENUE_NOT_FROZEN_BEFORE_TIP"),
                ({"games_captured": "2026-12-30T13:30:00-06:00"}, "CBB_VENUE_UTC_Z_TIME_REQUIRED"),
            ]):
                with self.subTest(over=over):
                    card, _, _ = run(Path(d) / str(i), **over)
                    row = next(r for r in card["rows"] if r["game_id"] == self.gid)
                    self.assertEqual(row["status"], "PASS")
                    self.assertEqual(row["pass_reason"], "NEUTRAL_SITE_UNVERIFIED:" + reason)
            with self.assertRaisesRegex(R.Hold, "CBBD_GAMES_SHA_REQUIRED"):
                run(Path(d) / "nosha", games_sha=None)
            with self.assertRaisesRegex(R.Hold, "VENUE_SOURCE_UNSUPPORTED"):
                run(Path(d) / "bad", venue_source="other")


class CliFixture(unittest.TestCase):
    def test_cbbd_cli_runs_without_espn_file_or_network(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            fx = d / "fx"; fx.mkdir()
            today, hist, boxes = load()
            (fx / "games.json").write_bytes(enc(today + hist))
            (fx / "boxes.json").write_bytes(enc(boxes))
            (fx / "ratings.json").write_bytes((FX / "ratings.json").read_bytes())
            (fx / "receipt.json").write_bytes((FX / "receipt.json").read_bytes())
            board = d / "board.csv"; board.write_text("sport,home,away,market,line,price_a,price_b\n")
            with mock.patch.object(R, "capture_raw", side_effect=AssertionError("provider capture")):
                rc = R.main(["--board", str(board), "--board-captured-utc", "2026-12-30T03:10:26Z",
                             "--season", "2027", "--private-dir", str(d / "priv"), "--out", str(d / "out"),
                             "--fixture-dir", str(fx), "--now", "2026-12-30T14:00:00Z",
                             "--venue-source", "cbbd"])
            self.assertEqual(rc, 0)
            reg = read_csv(d / "out" / "work" / "registry.csv")
            self.assertEqual(len(reg), 51)
            self.assertEqual({r["source_sha256"] for r in reg}, {sha((fx / "games.json").read_bytes())})
            receipts = json.loads((d / "out" / "receipts.json").read_text())
            self.assertNotIn("espn_scoreboard", [r["source"] for r in receipts])
            self.assertFalse((d / "priv" / "espn_scoreboard.raw.json").exists())

    def test_replay_cbbd_card_without_espn(self):
        import test_cbb_run_it_replay as RP
        import test_cbb_run_it as T
        import cbbd_paper_synthetic as S
        with tempfile.TemporaryDirectory() as d:
            ev = RP.make_evidence(d)
            cap = ev / "capture" / "games"
            today_path = next(cap.glob("cbbd_games_2027_X.raw.json"))
            today = json.loads(today_path.read_bytes())
            for g in today:
                g["venue"] = "Synthetic Arena"
            today_path.write_bytes(enc(today))
            th = sha(today_path.read_bytes())
            (cap / "cbbd_games_2027_X.manifest.json").write_text(
                json.dumps({"source_sha256": th, "local_observed_utc": T.OBS}))
            (cap / "espn_scoreboard.raw.json").unlink()
            receipts = [r for r in json.loads((ev / "card" / "receipts.json").read_text())
                        if r["source"] != "espn_scoreboard"]
            (ev / "card" / "receipts.json").write_text(json.dumps(receipts))
            season = json.loads((cap / "cbbd_games_season.raw.json").read_bytes())
            body = S.ratings_body()
            card, _, _ = R.build(work=Path(d) / "w", season=S.SEASON, now_utc=T.NOW, games=season + today,
                                 boxes=json.loads((cap / "cbbd_games_teams.raw.json").read_bytes()),
                                 observed_utc=T.OBS, ratings_body=body, ratings_receipt=S.receipt(body),
                                 espn=None, espn_sha=None, espn_captured=None, board_rows=T.BOARD,
                                 board_captured_utc="2026-11-21T14:30:00Z", venue_source="cbbd",
                                 games_sha=th, games_captured=T.OBS, venue_games=today)
            (ev / "card" / "cbb_card.json").write_text(json.dumps(card))
            self.assertTrue(R.replay(ev, S.SEASON, Path(d) / "replay"))
            self.assertEqual({r["source"] for r in read_csv(Path(d) / "replay" / "work" / "registry.csv")}, {"CBBD"})


if __name__ == "__main__":
    unittest.main()
