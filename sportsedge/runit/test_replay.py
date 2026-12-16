"""Replay one NFL dispatcher receipt from two OS processes. PAPER / 0u.

Each child prints the dispatcher receipt and nothing else. The parent reads
result_sha256 and projections from that receipt. The pinned digest is the
dispatcher result, not the #779 CBB card hash and not the #779 canonical hash.
"""
import hashlib
import json
import os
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
# The service file names the registry and the anchor. The child does not
# receive either path, and it does not read SPORTSEDGE_ANCHOR_DIR.
# This digest is the dispatcher receipt, not the #779 CBB hashes.
PINNED_DISPATCHER_RESULT_SHA256 = "4c8471f3c0b614f949bb64e9f2e8e2b51bf8912e8882912133eb2b6a350007ad"
# #779 pins these synthetic CBB hashes. They must not be reused here.
CBB_CARD_SHA256 = "d4a52585f925270f1022ec2a34c999e7e51288705e89105d7b7baf8201a19680"
CBB_CANONICAL_SHA256 = "50c348302f9b5301e4a8f37a0ac3f035705db031ff76fa767328bf73f62f45f6"
ROOT = Path(__file__).resolve().parents[2]
INPUTS = json.dumps({"base": {"ARI@SEA": {"away_pts": 20, "home_pts": 17, "source": "PINNED"}}}).encode()


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _child() -> None:
    import sportsedge.runit.dispatch as D

    got = D.dispatch(
        "NFL",
        model_sha256=_sha((D.ROOT / D.WIRED["NFL"]).read_bytes()),
        odds_snapshot_sha256=_sha(SECRET),
        inputs_sha256=_sha(INPUTS),
        seed=0,
        odds_bytes=SECRET,
        inputs_bytes=INPUTS,
        agent_id="grok-build",
        agent_token=TOKENS["grok-build"],
        code_sha256=D._code_pin("NFL"),
        commit_sha=D._head_commit(),
    )
    sys.stdout.write(json.dumps(got, sort_keys=True, separators=(",", ":"), allow_nan=False))
    sys.stdout.write("\n")


def _process() -> subprocess.CompletedProcess:
    env = os.environ.copy()
    env["SPORTSEDGE_RECEIPT_KEY"] = "test-only-receipt-key"
    env["SPORTSEDGE_AGENT_TOKENS"] = json.dumps(TOKENS)
    env["SPORTSEDGE_REPLAY"] = "1"
    env.pop("SPORTSEDGE_ANCHOR_DIR", None)
    env["PYTHONPATH"] = str(ROOT)
    return subprocess.run(
        [sys.executable, "-m", "sportsedge.runit.test_replay", "--child"],
        cwd=str(ROOT),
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
        config = ROOT / "sportsedge" / "runit" / "service.json"
        with tempfile.TemporaryDirectory() as root:
            registry = Path(root) / "registry"
            anchor = Path(root) / "anchors"
            registry.mkdir(mode=0o700)
            anchor.mkdir(mode=0o700)
            config.write_text(json.dumps({
                "registry_dir": str(registry),
                "anchor_dir": str(anchor),
            }))
            try:
                first_proc = _process()
                second_proc = _process()
            finally:
                config.unlink(missing_ok=True)
        self.assertEqual(first_proc.returncode, 0, first_proc.stderr)
        self.assertEqual(second_proc.returncode, 0, second_proc.stderr)
        first = json.loads(first_proc.stdout)
        second = json.loads(second_proc.stdout)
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
        secret = SECRET.decode()
        self.assertNotIn(secret, first_proc.stdout)
        self.assertNotIn(secret, second_proc.stdout)


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--child":
        _child()
    else:
        unittest.main()
