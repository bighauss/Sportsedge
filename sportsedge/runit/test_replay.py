"""Replay one NFL receipt from two checkouts. PAPER / 0u.

grok-build stores the receipt in checkout A. muse, in checkout B, gets
that receipt back and does not execute again. Both use the store outside
the checkout. This test does not delete that store: it restores whatever
was there. A stranger is refused.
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


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _capture(root: Path) -> dict:
    state = {}
    for name in ("registry", "anchor"):
        path = root / name
        if not path.exists():
            state[name] = None
            continue
        files = {}
        for item in path.rglob("*"):
            if item.is_file():
                files[str(item.relative_to(path))] = item.read_bytes()
        state[name] = files
    return state


def _restore(root: Path, state: dict) -> None:
    for name, files in state.items():
        path = root / name
        if files is None:
            if path.exists():
                shutil.rmtree(path)
            continue
        if path.exists():
            shutil.rmtree(path)
        path.mkdir(mode=0o700)
        os.chmod(path, 0o700)
        for rel, data in files.items():
            dest = path / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
            os.chmod(dest, 0o600)


def _ensure(root: Path) -> None:
    for name in ("registry", "anchor"):
        path = root / name
        path.mkdir(parents=True, mode=0o700, exist_ok=True)
        os.chmod(path, 0o700)


def _process(checkout: Path, agent_id: str) -> subprocess.CompletedProcess:
    env = os.environ.copy()
    env["SPORTSEDGE_RECEIPT_KEY"] = "test-only-receipt-key"
    env["SPORTSEDGE_AGENT_TOKENS"] = json.dumps(TOKENS)
    env["SPORTSEDGE_REPLAY"] = "1"
    env.pop("SPORTSEDGE_ANCHOR_DIR", None)
    env.pop("HOME", None)
    env["PYTHONPATH"] = str(checkout)
    token = TOKENS.get(agent_id, "not-a-token")
    script = (
        "import json,sys\n"
        "sys.path.insert(0, sys.argv[1])\n"
        "import sportsedge.runit.dispatch as D\n"
        "secret = b'DK-PRIVATE-LINE-DO-NOT-STORE-+110'\n"
        "inputs = json.dumps({'base': {'ARI@SEA': {'away_pts': 20, 'home_pts': 17, 'source': 'PINNED'}}}).encode()\n"
        "def sha(raw):\n"
        "    import hashlib\n"
        "    return hashlib.sha256(raw).hexdigest()\n"
        "got = D.dispatch('NFL', model_sha256=sha((D.ROOT / D.WIRED['NFL']).read_bytes()), "
        "odds_snapshot_sha256=sha(secret), inputs_sha256=sha(inputs), seed=0, "
        "odds_bytes=secret, inputs_bytes=inputs, agent_id=sys.argv[2], "
        "agent_token=sys.argv[3], code_sha256=D._code_pin('NFL'), "
        "commit_sha=D._head_commit())\n"
        "sys.stdout.write(json.dumps(got, sort_keys=True, separators=(',', ':'), allow_nan=False))\n"
    )
    return subprocess.run(
        [sys.executable, "-c", script, str(checkout), agent_id, token],
        cwd=str(checkout),
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )


class Replay(unittest.TestCase):
    def test_two_checkouts_share_one_pinned_nfl_receipt(self):
        import sportsedge.runit.dispatch as D

        self.assertNotEqual(PINNED_DISPATCHER_RESULT_SHA256, CBB_CARD_SHA256)
        self.assertNotEqual(PINNED_DISPATCHER_RESULT_SHA256, CBB_CANONICAL_SHA256)
        store = D._service_root()
        before = _capture(store)
        _ensure(store)
        for name in ("registry", "anchor"):
            path = store / name
            for item in list(path.iterdir()):
                if item.is_file() or item.is_symlink():
                    item.unlink()
                else:
                    shutil.rmtree(item)
        parents = []
        try:
            checkouts = []
            for name in ("se-replay-a-", "se-replay-b-"):
                parent = Path(tempfile.mkdtemp(prefix=name))
                parents.append(parent)
                checkout = parent / "checkout"
                created = subprocess.run(
                    ["git", "-C", str(ROOT), "worktree", "add", "--detach", str(checkout), "HEAD"],
                    capture_output=True, text=True, check=False,
                )
                self.assertEqual(created.returncode, 0, created.stderr)
                checkouts.append(checkout)
            decoy = checkouts[0] / "sportsedge" / "runit" / "service-var"
            decoy.mkdir(parents=True)
            (decoy / "decoy").write_text("not-the-store")
            first_proc = _process(checkouts[0], "grok-build")
            shutil.rmtree(decoy)
            second_proc = _process(checkouts[1], "muse")
            chat_proc = _process(checkouts[0], "chatgpt")
            third_proc = _process(checkouts[1], "stranger")
            self.assertEqual(first_proc.returncode, 0, first_proc.stderr)
            self.assertEqual(second_proc.returncode, 0, second_proc.stderr)
            self.assertEqual(chat_proc.returncode, 0, chat_proc.stderr)
            self.assertEqual(third_proc.returncode, 0, third_proc.stderr)
            first = json.loads(first_proc.stdout)
            second = json.loads(second_proc.stdout)
            chat = json.loads(chat_proc.stdout)
            third = json.loads(third_proc.stdout)
            self.assertEqual(first["agent_id"], "grok-build")
            self.assertFalse(first["duplicate"])
            self.assertTrue(second["duplicate"])
            self.assertTrue(chat["duplicate"])
            self.assertEqual(first["request_key"], second["request_key"])
            self.assertEqual(first["request_key"], chat["request_key"])
            for got in (first, second, chat):
                reasons = got.get("hold_reasons") or []
                self.assertNotIn("UNAUTHORIZED_AGENT", reasons)
                self.assertNotIn("AGENT_AUTH_UNAVAILABLE", reasons)
                self.assertEqual(got["result_sha256"], PINNED_DISPATCHER_RESULT_SHA256)
                self.assertEqual(got["projections"], {"ARI@SEA": [20.0, 17.0]})
                self.assertEqual(got["official_counted"], 0)
                self.assertEqual(got["approved_stake_u"], 0)
                self.assertIsNone(got["card"])
            self.assertIn("UNAUTHORIZED_AGENT", third["hold_reasons"])
            self.assertFalse(third["persisted"])
            secret = SECRET.decode()
            for proc in (first_proc, second_proc, chat_proc, third_proc):
                self.assertNotIn(secret, proc.stdout)
            rows = [
                json.loads(line)
                for line in (store / "registry" / "audit.jsonl").read_text().splitlines()
                if line
            ]
            stored = [row for row in rows if row["kind"] == "STORED" and row["request_key"] == first["request_key"]]
            reused = [row for row in rows if row["kind"] == "DUPLICATE" and row["request_key"] == first["request_key"]]
            self.assertEqual(len(stored), 1)
            self.assertEqual(stored[0]["agent_id"], "grok-build")
            self.assertEqual({row["agent_id"] for row in reused}, {"muse", "chatgpt"})
            self.assertFalse(decoy.exists())
        finally:
            for parent in parents:
                checkout = parent / "checkout"
                subprocess.run(
                    ["git", "-C", str(ROOT), "worktree", "remove", "--force", str(checkout)],
                    capture_output=True, text=True, check=False,
                )
                shutil.rmtree(parent, ignore_errors=True)
            _restore(store, before)


if __name__ == "__main__":
    unittest.main()
