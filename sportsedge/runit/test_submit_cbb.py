"""Two agents, two separate service homes, one CBB board (SYNTHETIC fixtures: made-up teams
and prices). This proves the mechanics of the cross-agent test end to end through the real
dispatcher and the real CBB runner. It is not the owner's acceptance test, which needs his
real private screenshots and two independently authenticated agents."""
import base64
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from sportsedge.runit import acceptance as A
from sportsedge.runit import submit_cbb as S
from sportsedge.runit.test_dispatch import AUDIT_TOKENS, TOKENS, IsolatedHome

CBB = Path(__file__).resolve().parents[2] / "models" / "cbb"
sys.path.insert(0, str(CBB))
import test_cbb_run_it as T  # noqa: E402
import cbbd_paper_synthetic as SY  # noqa: E402

BOARD_UTC = "2026-11-21T14:30:00Z"


def _inputs(board=None):
    games, boxes = T.provider()
    body = SY.ratings_body()
    doc = dict(season=SY.SEASON, now_utc="2026-11-21T15:00:00Z", captured_utc=BOARD_UTC,
               games=games, boxes=boxes, observed_utc=T.OBS,
               ratings_body={"b64": base64.b64encode(body).decode()}, ratings_receipt=SY.receipt(body),
               espn=T.espn(), espn_sha="e" * 64, espn_captured="2026-11-21T14:30:00Z",
               board_rows=board or T.BOARD, board_captured_utc=BOARD_UTC)
    return S._canonical(doc)


def _shots(d, names):
    paths = []
    for name in names:
        p = Path(d) / name
        p.write_bytes(("synthetic screenshot " + name).encode())
        paths.append(p)
    return paths


class TwoAgents(unittest.TestCase):
    def setUp(self):
        os.environ["SPORTSEDGE_RECEIPT_KEY"] = "test-only-receipt-key"
        os.environ["SPORTSEDGE_AGENT_TOKENS"] = json.dumps(TOKENS)
        os.environ["SPORTSEDGE_AUDIT_TOKENS"] = json.dumps(AUDIT_TOKENS)
        os.environ["SPORTSEDGE_REPLAY"] = "1"
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        for k in ("SPORTSEDGE_RECEIPT_KEY", "SPORTSEDGE_AGENT_TOKENS", "SPORTSEDGE_AUDIT_TOKENS",
                  "SPORTSEDGE_REPLAY"):
            os.environ.pop(k, None)
        self.tmp.cleanup()

    def run_agent(self, agent, shots, inputs):
        home = IsolatedHome()      # each agent has its own service store
        try:
            return S.submit(agent=agent, token=TOKENS[agent], odds_bytes=S.screenshot_manifest(shots),
                            inputs_bytes=inputs)
        finally:
            home.close()

    def test_same_board_from_two_agents_gives_the_same_fingerprint(self):
        shots = _shots(self.tmp.name, ["a.png", "b.png"])
        one = self.run_agent("claude", shots, _inputs())
        two = self.run_agent("chatgpt", list(reversed(shots)), _inputs())   # other attach order
        self.assertIsNotNone(one["acceptance"]["sections"]["final_card_hash"])
        self.assertEqual(one["hold_reasons"], two["hold_reasons"])
        result = A.compare(one["acceptance"], two["acceptance"])
        self.assertEqual(result["verdict"], "PASS", result)
        self.assertEqual(one["request_key"], two["request_key"])

    def test_claude_and_dot_match_on_the_same_board(self):
        shots = _shots(self.tmp.name, ["a.png", "b.png"])
        one = self.run_agent("claude", shots, _inputs())
        two = self.run_agent("dot", shots[::-1], _inputs())
        self.assertEqual(A.compare(one["acceptance"], two["acceptance"])["verdict"], "PASS")

    def test_dot_cannot_run_with_its_audit_token(self):
        home = IsolatedHome()
        try:
            shots = _shots(self.tmp.name, ["a.png"])
            out = S.submit(agent="dot", token=AUDIT_TOKENS["dot"], odds_bytes=S.screenshot_manifest(shots),
                           inputs_bytes=_inputs())
        finally:
            home.close()
        self.assertIsNone(out.get("acceptance"))
        self.assertEqual(out["hold_reasons"], ["UNAUTHORIZED_AGENT"])

    def test_changed_odds_fail_the_comparison(self):
        shots = _shots(self.tmp.name, ["a.png"])
        board = [dict(r) for r in T.BOARD]
        board[0]["price_a"] = "-115"
        one = self.run_agent("claude", shots, _inputs())
        two = self.run_agent("chatgpt", shots, _inputs(board))
        result = A.compare(one["acceptance"], two["acceptance"])
        self.assertEqual(result["verdict"], "FAIL")
        self.assertEqual(result["sections"]["extracted_markets"], "DIFFERENT")

    def test_three_agents_compare_against_the_first(self):
        shots = _shots(self.tmp.name, ["a.png"])
        runs = [self.run_agent(a, shots, _inputs())["acceptance"] for a in ("claude", "chatgpt", "muse")]
        self.assertEqual(A.compare_all(runs)["verdict"], "PASS")
        runs[2] = dict(runs[2], sections=dict(runs[2]["sections"], fair_odds="0" * 64))
        self.assertEqual(A.compare_all(runs)["verdict"], "FAIL")

    def test_public_summary_carries_no_card_rows(self):
        shots = _shots(self.tmp.name, ["a.png"])
        summary = S.public_summary(self.run_agent("claude", shots, _inputs()))
        self.assertEqual(set(summary), {"agent_id", "commit_sha", "hold_reasons", "duplicate", "acceptance"})
        self.assertNotIn("Synthetic", json.dumps(summary))

    def test_screenshot_order_does_not_change_the_odds_snapshot(self):
        shots = _shots(self.tmp.name, ["a.png", "b.png", "c.png"])
        self.assertEqual(S.screenshot_manifest(shots), S.screenshot_manifest(shots[::-1]))


if __name__ == "__main__":
    unittest.main()
