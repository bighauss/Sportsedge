"""Board converter v2.1.1 staged in the repo, and the runner's whole-board status rule (SYNTHETIC).

Provenance: the operator's Drive original is 2.1.1-adopted-20261214, sha256
2c00b1904343dcc1f0267df004a58d4f5db0d1dc26b216ff0a775d57aaacfed1 (38,510 bytes), left untouched.
The repo copy removes only the two module-docstring sentences that quoted real Dec 14 DraftKings
prices; every line of code is identical (module AST equal apart from the docstring). Repo copy
sha256 is pinned below. All boards here are synthetic teams and prices, not captured odds.
"""
import csv, hashlib, json, os, tempfile, unittest
from pathlib import Path

import board_convert_cbb as BC
import cbb_run_it as R

ORIGINAL_SHA256 = "2c00b1904343dcc1f0267df004a58d4f5db0d1dc26b216ff0a775d57aaacfed1"
REPO_COPY_SHA256 = "0521f1456cabebefc8d8ffcad40d3b0cedc0159dbe5356aac47d372260d8684a"

LANE = """game,market,team,player,line,over_price,under_price,capture_time_ct
Synth Away @ Synth Home,Spread,,,-6.5,-110,-110,10:00 AM
Synth Away @ Synth Home,Moneyline,,,,-250,+200,10:00 AM
Synth Away @ Synth Home,Total,,,140.5,-110,-110,10:00 AM
Synth Away @ Synth Home,Team Total,Synth Home,,73.5,-110,-110,10:00 AM
Synth Away @ Synth Home,Team Total,Synth Away,,67.5,-110,-110,10:00 AM
"""
SCAN = "900001 Synth Away @ Synth Home 7:00 PM\n"


def read(path):
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


class StagedConverter(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = Path(self.tmp.name)
        (self.d / "lane.csv").write_text(LANE)
        (self.d / "scan.txt").write_text(SCAN)
        self.board = self.d / "board.csv"

    def tearDown(self):
        self.tmp.cleanup()

    def convert(self, *keying):
        return BC.main(["--in", str(self.d / "lane.csv"), "--scan", str(self.d / "scan.txt"),
                        "--date", "2026-01-10", "--out", str(self.board), *keying])

    def test_repo_copy_is_the_pinned_trimmed_file(self):
        body = Path(BC.__file__).read_bytes()
        self.assertEqual(hashlib.sha256(body).hexdigest(), REPO_COPY_SHA256)
        self.assertEqual(BC.CONVERTER_VERSION, "2.1.1-adopted-20261214")
        self.assertEqual(BC.BOARD_SCHEMA_VERSION, "2.1")

    def test_confirmed_orientation_prices_every_row(self):
        self.assertEqual(self.convert("--spread-keying", "home", "--ml-keying", "home"), 0)
        rows = read(self.board)
        self.assertEqual({r["status"] for r in rows}, {"PRICED"})
        self.assertEqual(len(rows), 5)
        priced, held = BC.check_board(str(self.board))
        self.assertEqual((len(priced), len(held)), (5, 0))

    def test_unbound_sidecar_holds_spread_and_moneyline_only(self):
        Path(str(self.d / "lane.csv") + ".keying.json").write_text(
            json.dumps({"spread": "home", "moneyline": "home"}))      # no capture_sha256
        self.assertEqual(self.convert(), 0)
        held = {r["market"] for r in read(self.board) if r["status"] == "HELD_ORIENTATION_UNVERIFIED"}
        self.assertEqual(held, {"SPREAD", "ML"})
        self.assertEqual(len(read(str(self.board) + ".held.csv")), 2)
        kept, refused = R.admit_converter_status(read(self.board))
        self.assertEqual(sorted(r["market"] for r in kept), ["TOTAL", "TT_AWAY", "TT_HOME"])
        self.assertEqual(len(refused), 2)

    def test_undeclared_keying_writes_no_board(self):
        self.assertEqual(self.convert(), 3)
        self.assertFalse(self.board.exists())

    def test_reference_checker_fails_closed(self):
        self.board.write_text("sport,home,away,market,line,price_a,price_b\n"
                              "CBB,Synth Home,Synth Away,SPREAD,-6.5,-110,-110\n")
        with self.assertRaises(BC.BoardContractError):
            BC.check_board(str(self.board))
        self.board.write_text("sport,home,away,market,status\nCBB,Synth Home,Synth Away,SPREAD,MAYBE\n")
        with self.assertRaises(BC.BoardContractError):
            BC.check_board(str(self.board))


class WholeBoardStatusRule(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.board = Path(self.tmp.name) / "board.csv"

    def tearDown(self):
        self.tmp.cleanup()

    def log(self, body):
        Path(str(self.board) + ".log.json").write_text(body)

    def test_converter_board_without_status_column_is_refused_whole(self):
        self.log(json.dumps({"board_schema_version": "2.1"}))
        with self.assertRaisesRegex(R.Hold, "^CONVERTER_STATUS_COLUMN_MISSING"):
            R.require_converter_status(self.board, ["sport", "home", "away", "market", "line"])

    def test_pre_status_converter_log_is_refused_whole(self):
        self.log(json.dumps({"converter_version": "2.0"}))
        with self.assertRaisesRegex(R.Hold, "^CONVERTER_STATUS_COLUMN_MISSING"):
            R.require_converter_status(self.board, ["sport", "home", "away", "market", "line"])

    def test_converter_board_with_status_column_passes(self):
        self.log(json.dumps({"board_schema_version": "2.1"}))
        self.assertEqual(R.require_converter_status(self.board, ["market", "status"]), "2.1")

    def test_unreadable_converter_log_fails_closed(self):
        self.log("{not json")
        with self.assertRaisesRegex(R.Hold, "^CONVERTER_LOG_UNREADABLE"):
            R.require_converter_status(self.board, ["market", "status"])

    def test_normalized_board_without_converter_log_is_unchanged(self):
        self.assertIsNone(R.require_converter_status(self.board, ["sport", "home", "away", "market", "line"]))


if __name__ == "__main__":
    unittest.main()
