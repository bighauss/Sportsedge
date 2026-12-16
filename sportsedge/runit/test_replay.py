"""Replay one NFL dispatcher receipt from two OS processes. PAPER / 0u.

The children run in a disposable git worktree. grok-build stores the
receipt. muse, with the same pins, gets that receipt back and does not
execute again. A stranger is refused. This test does not delete this
checkout's service-var.
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SECRET = b"DK-PRIVATE-LINE-DO-NOT-STORE-+110"
TOKENS = {
    "grok-build": "grok-build-test-token",
    "muse": "muse-test-token-value",
    "chatgpt": "chatgpt-test-token-xx",
    "grok-bot": "grok-bot-test-token-x",
    "rocky": "rocky-test-token-xxxx",
}
# Observed from two processes on the ARI@SEA 20/17 base.
# The child uses this interpreter, not a hard-coded python3.11.
# This digest is the dispatcher receipt, not the #779 CBB hashes.
PINNED_DISPATCHER_RESULT_SHA256 = "4c8471f3c0b614f949bb64e9f2e8e2b51bf8912e8882912133eb2b6a350007ad"
# #779 pins these synthetic CBB hashes. They must not be reused here.
CBB_CARD_SHA256 = "d4a52585f925270f1022ec2a34c999e7e51288705e89105d7b7baf8201a19680"
CBB_CANONICAL_SHA256 = "50c348302f9b5301e4a8f37a0ac3f035705db031ff76fa767328bf73f62f45f6"
ROOT = Path(__file__).resolve().parents[2]
INPUTS = json.dumps({"base": {"ARI@SEA": {"away_pts": 20, "home_pts": 17, "source": "PINNED"}}}).encode()
LOCAL_STORE = ROOT / "sportsedge" / "runit" / "service-var"


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _store_snapshot(root: Path) -> dict:
    """File hashes under a store. Missing store is an empty snapshot."""
    if not root.exists():
        return {}
    found = {}
    for path in sorted(root.rglob("*")):
        if path.is_file():
            found[str(path.relative_to(root))] = _sha(path.read_bytes())
    return found


def _child() -> None:
    import sportsedge.runit.dispatch as D

    agent_id = sys.argv[2]
    got = D.dispatch(
        "NFL",
        model_sha256=_sha((D.ROOT / D.WIRED["NFL"]).read_bytes()),
        odds_snapshot_sha256=_sha(SECRET),
        inputs_sha256=_sha(INPUTS),
        seed=0,
        odds_bytes=SECRET,
        inputs_bytes=INPUTS,
        agent_id=agent_id,
        agent_token=sys.argv[3],
        code_sha256=D._code_pin("NFL"),
        commit_sha=D._head_commit(),
    )
    sys.stdout.write(json.dumps(got, sort_keys=True, separators=(",", ":"), allow_nan=False))
    sys.stdout.write("\n")


def _process(checkout: Path, agent_id: str) -> subprocess.CompletedProcess:
    env = os.environ.copy()
    env["SPORTSEDGE_RECEIPT_KEY"] = "test-only-receipt-key"
    env["SPORTSEDGE_AGENT_TOKENS"] = json.dumps(TOKENS)
    env["SPORTSEDGE_REPLAY"] = "1"
    env.pop("SPORTSEDGE_ANCHOR_DIR", None)
    env["PYTHONPATH"] = str(checkout)
    token = TOKENS.get(agent_id, "not-a-token")
    return subprocess.run(
        [sys.executable, "-m", "sportsedge.runit.test_replay", "--child", agent_id, token],
        cwd=str(checkout),
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )


class Replay(unittest.TestCase):
    def test_two_processes_share_one_pinned_nfl_receipt(self):
        self.assertNotEqual(PINNED_DISPATCHER_RESULT_SHA256, CBB_CARD_SHA256)
        self.assertNotEqual(PINNED_DISPATCHER_RESULT_SHA256, CBB_CANONICAL_SHA256)
        before = _store_snapshot(LOCAL_STORE)
        parent = Path(tempfile.mkdtemp(prefix="se-replay-checkout-"))
        checkout = parent / "checkout"
        added = False
        try:
            created = subprocess.run(
                ["git", "-C", str(ROOT), "worktree", "add", "--detach", str(checkout), "HEAD"],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(created.returncode, 0, created.stderr)
            added = True
            shutil.copyfile(
                ROOT / "sportsedge" / "runit" / "test_replay.py",
                checkout / "sportsedge" / "runit" / "test_replay.py",
            )
            first_proc = _process(checkout, "grok-build")
            second_proc = _process(checkout, "muse")
            third_proc = _process(checkout, "stranger")
            self.assertEqual(first_proc.returncode, 0, first_proc.stderr)
            self.assertEqual(second_proc.returncode, 0, second_proc.stderr)
            self.assertEqual(third_proc.returncode, 0, third_proc.stderr)
            first = json.loads(first_proc.stdout)
            second = json.loads(second_proc.stdout)
            third = json.loads(third_proc.stdout)
            self.assertEqual(first["agent_id"], "grok-build")
            self.assertFalse(first["duplicate"])
            self.assertTrue(second["duplicate"])
            self.assertEqual(first["request_key"], second["request_key"])
            self.assertEqual(first["result_sha256"], second["result_sha256"])
            self.assertEqual(first["result_sha256"], PINNED_DISPATCHER_RESULT_SHA256)
            self.assertEqual(second["result_sha256"], PINNED_DISPATCHER_RESULT_SHA256)
            self.assertEqual(first["projections"], {"ARI@SEA": [20.0, 17.0]})
            self.assertEqual(second["projections"], {"ARI@SEA": [20.0, 17.0]})
            self.assertEqual(first["official_counted"], 0)
            self.assertEqual(second["official_counted"], 0)
            self.assertEqual(first["approved_stake_u"], 0)
            self.assertEqual(second["approved_stake_u"], 0)
            self.assertIsNone(first["card"])
            self.assertIsNone(second["card"])
            self.assertIn("UNAUTHORIZED_AGENT", third["hold_reasons"])
            self.assertFalse(third["persisted"])
            self.assertIsNone(third["card"])
            secret = SECRET.decode()
            self.assertNotIn(secret, first_proc.stdout)
            self.assertNotIn(secret, second_proc.stdout)
            self.assertNotIn(secret, third_proc.stdout)
            audit = checkout / "sportsedge" / "runit" / "service-var" / "registry" / "audit.jsonl"
            rows = [json.loads(line) for line in audit.read_text().splitlines() if line]
            stored = [row for row in rows if row["kind"] == "STORED"]
            reused = [row for row in rows if row["kind"] == "DUPLICATE"]
            self.assertEqual(len(stored), 1)
            self.assertEqual(stored[0]["agent_id"], "grok-build")
            self.assertEqual(len(reused), 1)
            self.assertEqual(reused[0]["agent_id"], "muse")
            self.assertEqual(_store_snapshot(LOCAL_STORE), before)
        finally:
            if added:
                subprocess.run(
                    ["git", "-C", str(ROOT), "worktree", "remove", "--force", str(checkout)],
                    capture_output=True, text=True, check=False,
                )
            if parent.exists():
                parent.rmdir() if not any(parent.iterdir()) else None

    def test_grok_build_and_chatgpt_both_authenticate_on_pinned_nfl(self):
        """Two authorized agents, same pins, same disposable worktree.

        Different agent ids are different requests. The second call does
        not have to be duplicate=true. Both hashes stay the pinned
        dispatcher digest. This does not delete the checkout service-var.
        """
        self.assertNotEqual(PINNED_DISPATCHER_RESULT_SHA256, CBB_CARD_SHA256)
        self.assertNotEqual(PINNED_DISPATCHER_RESULT_SHA256, CBB_CANONICAL_SHA256)
        before = _store_snapshot(LOCAL_STORE)
        parent = Path(tempfile.mkdtemp(prefix="se-replay-agents-"))
        checkout = parent / "checkout"
        added = False
        try:
            created = subprocess.run(
                ["git", "-C", str(ROOT), "worktree", "add", "--detach", str(checkout), "HEAD"],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(created.returncode, 0, created.stderr)
            added = True
            shutil.copyfile(
                ROOT / "sportsedge" / "runit" / "test_replay.py",
                checkout / "sportsedge" / "runit" / "test_replay.py",
            )
            grok_proc = _process(checkout, "grok-build")
            chat_proc = _process(checkout, "chatgpt")
            self.assertEqual(grok_proc.returncode, 0, grok_proc.stderr)
            self.assertEqual(chat_proc.returncode, 0, chat_proc.stderr)
            grok = json.loads(grok_proc.stdout)
            chat = json.loads(chat_proc.stdout)
            for got in (grok, chat):
                reasons = got.get("hold_reasons") or []
                self.assertNotIn("UNAUTHORIZED_AGENT", reasons)
                self.assertNotIn("AGENT_AUTH_UNAVAILABLE", reasons)
                self.assertIsNone(got["card"])
                self.assertEqual(got["official_counted"], 0)
                self.assertEqual(got["result_sha256"], PINNED_DISPATCHER_RESULT_SHA256)
            both_persisted = bool(grok.get("persisted")) and bool(chat.get("persisted"))
            both_projected = grok.get("projections") is not None and chat.get("projections") is not None
            self.assertTrue(both_persisted or both_projected)
            secret = SECRET.decode()
            self.assertNotIn(secret, grok_proc.stdout)
            self.assertNotIn(secret, chat_proc.stdout)
            self.assertEqual(_store_snapshot(LOCAL_STORE), before)
        finally:
            if added:
                subprocess.run(
                    ["git", "-C", str(ROOT), "worktree", "remove", "--force", str(checkout)],
                    capture_output=True, text=True, check=False,
                )
            if parent.exists():
                parent.rmdir() if not any(parent.iterdir()) else None


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--child":
        _child()
    else:
        unittest.main()
