import json
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_it_bridge as B  # noqa: E402
import run_it_bridge_main as M  # noqa: E402

NOW = datetime(2026, 11, 28, 18, 0, tzinfo=timezone.utc)
HDR = ",".join(B.CBB_HEADER)


def row(market="SPREAD", line="4.5", a="-110", b="-110", player="", cap="2026-11-28T17:30:00Z",
        tip="2026-11-28T23:00:00Z", ev="35083406"):
    return ",".join(["CBB", "Saint Bonaventure", "Belmont", market, line, a, b, "FG", player, ev,
                     tip, cap, "screenshot", ""])


def block(**kw):
    req = {"schema": B.SCHEMA, "request_id": "cbb-test-1", "sport": "CBB",
           "capture_source": "screenshot", "captured_utc": "2026-11-28T17:30:00Z",
           "board_csv": "\n".join([HDR, row()])}
    req.update(kw)
    return "RUN IT CBB\n```sportsedge-run-it\n" + json.dumps(req) + "\n```"


def event(body, login="bighauss", typ="User"):
    return {"comment": {"body": body, "user": {"login": login, "type": typ}}}


class Parse(unittest.TestCase):
    def test_plain_comment_ignored(self):
        self.assertIsNone(B.parse_comment("RUN IT CBB please"))

    def test_valid(self):
        self.assertEqual(B.parse_comment(block())["sport"], "CBB")

    def test_malformed_json(self):
        with self.assertRaisesRegex(B.BridgeError, "REQUEST_JSON"):
            B.parse_comment("```sportsedge-run-it\n{not json\n```")

    def test_duplicate_key(self):
        with self.assertRaisesRegex(B.BridgeError, "DUPLICATE_KEY"):
            B.parse_comment('```sportsedge-run-it\n{"schema":"x","schema":"y"}\n```')

    def test_unknown_field(self):
        with self.assertRaisesRegex(B.BridgeError, "UNKNOWN_FIELD"):
            B.parse_comment(block(stake="5u"))

    def test_nfl_blocked_explicitly(self):
        with self.assertRaisesRegex(B.BridgeError, "NFL_RUNNER_NOT_ON_MAIN"):
            B.parse_comment(block(sport="NFL"))

    def test_bad_request_id_cannot_inject(self):
        with self.assertRaisesRegex(B.BridgeError, "REQUEST_ID"):
            B.parse_comment(block(request_id="x; rm -rf /"))


class Normalize(unittest.TestCase):
    def norm(self, *rows):
        return B.normalize_cbb("\n".join([HDR, *rows]), "2026-11-28T17:30:00Z", NOW)

    def test_kept(self):
        text, excl, c = self.norm(row(), row("TOTAL", "137.5"))
        self.assertEqual(c["rows_kept"], 2)
        self.assertEqual(excl, [])
        self.assertTrue(text.startswith('"sport"'))

    def test_missing_price(self):
        _, excl, _ = self.norm(row(), row("TOTAL", "137.5", a=""))
        self.assertEqual(excl[0]["reason"], "ROW_MISSING_PRICE")

    def test_invalid_market_identity(self):
        _, excl, _ = self.norm(row(), row("spread lol"))
        self.assertEqual(excl[0]["reason"], "ROW_MARKET_IDENTITY")

    def test_player_prop_needs_player(self):
        _, excl, _ = self.norm(row(), row("PLAYER_POINTS_AT_LEAST", "10", b=""))
        self.assertEqual(excl[0]["reason"], "ROW_PLAYER_IDENTITY")

    def test_duplicate(self):
        _, excl, c = self.norm(row(), row())
        self.assertEqual((c["rows_kept"], excl[0]["reason"]), (1, "DUPLICATE"))

    def test_newer_capture_wins(self):
        text, excl, _ = self.norm(row(a="-110", cap="2026-11-28T17:00:00Z"),
                                  row(a="-120", b="+100", cap="2026-11-28T17:40:00Z"))
        self.assertIn('"-120"', text)
        self.assertNotIn('"-110","-110"', text)
        self.assertEqual(excl[0]["reason"], "SUPERSEDED_BY_NEWER_CAPTURE")

    def test_same_time_conflict_drops_both(self):
        _, excl, c = self.norm(row(), row("SPREAD", "4.5", a="-120", b="+100"), row("TOTAL", "137.5"))
        self.assertEqual(c["rows_kept"], 1)
        self.assertEqual({e["reason"] for e in excl}, {"CONFLICT_SAME_TIMESTAMP"})

    def test_stale_row(self):
        _, excl, _ = self.norm(row(), row("TOTAL", "137.5", cap="2026-11-27T01:00:00Z"))
        self.assertEqual(excl[0]["reason"], "ROW_STALE")

    def test_started_game(self):
        _, excl, _ = self.norm(row(), row("TOTAL", "137.5", tip="2026-11-28T17:00:00Z"))
        self.assertEqual(excl[0]["reason"], "ROW_STARTED")

    def test_stale_capture_blocks_request(self):
        with self.assertRaisesRegex(B.BridgeError, "CAPTURE_STALE"):
            B.normalize_cbb("\n".join([HDR, row()]), "2026-11-27T00:00:00Z", NOW)

    def test_no_valid_rows(self):
        with self.assertRaisesRegex(B.BridgeError, "NO_VALID_ROWS"):
            self.norm(row(a=""))

    def test_deterministic_replay(self):
        a = self.norm(row(), row("TOTAL", "137.5"))
        b = self.norm(row(), row("TOTAL", "137.5"))
        self.assertEqual(B.capture_sha(a[0]), B.capture_sha(b[0]))


class Decide(unittest.TestCase):
    def test_unauthorized(self):
        st = M.decide(event(block(), login="stranger"), [], NOW)
        self.assertEqual((st["state"], st["reason"]), ("BLOCKED", "UNAUTHORIZED_AUTHOR"))
        self.assertFalse(st["author_ok"])

    def test_bot_never_recurses(self):
        st = M.decide(event(block(), login="github-actions[bot]", typ="Bot"), [], NOW)
        self.assertEqual(st["state"], "IGNORED")

    def test_accepted(self):
        st = M.decide(event(block()), [], NOW)
        self.assertEqual(st["state"], "ACCEPTED")
        self.assertEqual(len(st["capture_sha256"]), 64)

    def test_idempotent(self):
        prior = [{"user": {"login": "github-actions[bot]"}, "body": "ACCEPTED request `cbb-test-1`"}]
        self.assertEqual(M.decide(event(block()), prior, NOW)["reason"], "ALREADY_PROCESSED")

    def test_chunked(self):
        p1 = block(part=1, parts=2, board_csv="\n".join([HDR, row()]))
        p2 = block(part=2, parts=2, board_csv=row("TOTAL", "137.5"))
        self.assertEqual(M.decide(event(p1), [], NOW)["state"], "WAITING")
        prior = [{"user": {"login": "bighauss"}, "body": p1}]
        st = M.decide(event(p2), prior, NOW)
        self.assertEqual((st["state"], st["counts"]["rows_kept"]), ("ACCEPTED", 2))

    def test_cfb(self):
        lines = {"lines": [{"awayTeam": "BYU", "homeTeam": "Kansas", "spread": 4.5},
                           {"awayTeam": "BYU", "homeTeam": "Kansas", "spread": 4.5}]}
        body = "```sportsedge-run-it\n" + json.dumps({
            "schema": B.SCHEMA, "request_id": "cfb-test-1", "sport": "CFB",
            "capture_source": "muse", "captured_utc": "2026-11-28T17:30:00Z",
            "lines_json": lines}) + "\n```"
        st = M.decide(event(body), [], NOW)
        self.assertEqual((st["state"], st["counts"]["rows_kept"]), ("ACCEPTED", 1))
        self.assertEqual(st["_exclusions"][0]["reason"], "DUPLICATE")


if __name__ == "__main__":
    unittest.main()
