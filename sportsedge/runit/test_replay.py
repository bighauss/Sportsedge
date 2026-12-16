"""Replay one NFL receipt in an isolated home. PAPER / 0u.

The children patch the password lookup to a temporary directory. They
do not write /etc/passwd or /etc/group, and this test does not create,
clear, or restore the operator registry. grok-build and muse start
together. One receipt is stored. chatgpt reuses it. A stranger is refused.
"""
import hashlib
import json
import os
import pwd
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
PINNED_DISPATCHER_RESULT_SHA256 = "4c8471f3c0b614f949bb64e9f2e8e2b51bf8912e8882912133eb2b6a350007ad"
CBB_CARD_SHA256 = "d4a52585f925270f1022ec2a34c999e7e51288705e89105d7b7baf8201a19680"
CBB_CANONICAL_SHA256 = "50c348302f9b5301e4a8f37a0ac3f035705db031ff76fa767328bf73f62f45f6"
ROOT = Path(__file__).resolve().parents[2]
_REAL_GETPWUID = pwd.getpwuid


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _operator_store() -> Path:
    return Path(_REAL_GETPWUID(os.getuid()).pw_dir) / ".local" / "share" / "sportsedge" / "runit"


def _snapshot(root: Path):
    if not root.exists():
        return None
    found = {}
    for path in sorted(root.rglob("*")):
        if path.is_file():
            found[str(path.relative_to(root))] = _sha(path.read_bytes())
    return found


def _share(root: Path) -> None:
    for dirpath, _dirnames, filenames in os.walk(root):
        os.chmod(dirpath, 0o755)
        for name in filenames:
            os.chmod(Path(dirpath) / name, 0o644)


def _command(checkout: Path, agent_id: str, home: Path):
    env = os.environ.copy()
    env["SPORTSEDGE_RECEIPT_KEY"] = "test-only-receipt-key"
    env["SPORTSEDGE_AGENT_TOKENS"] = json.dumps(TOKENS)
    env["SPORTSEDGE_REPLAY"] = "1"
    env.pop("SPORTSEDGE_ANCHOR_DIR", None)
    env.pop("HOME", None)
    env["PYTHONPATH"] = str(checkout)
    token = TOKENS.get(agent_id, "not-a-token")
    script = (
        "import json,os,pwd,sys\n"
        "home = sys.argv[2]\n"
        "class Identity:\n"
        "    def __init__(self, directory):\n"
        "        self.pw_dir = directory\n"
        "        self.pw_uid = os.getuid()\n"
        "pwd.getpwuid = lambda uid, home=home: Identity(home)\n"
        "sys.path.insert(0, sys.argv[1])\n"
        "import sportsedge.runit.dispatch as D\n"
        "secret = b'DK-PRIVATE-LINE-DO-NOT-STORE-+110'\n"
        "inputs = json.dumps({'base': {'ARI@SEA': {'away_pts': 20, 'home_pts': 17, 'source': 'PINNED'}}}).encode()\n"
        "def sha(raw):\n"
        "    import hashlib\n"
        "    return hashlib.sha256(raw).hexdigest()\n"
        "got = D.dispatch('NFL', model_sha256=sha((D.ROOT / D.WIRED['NFL']).read_bytes()), "
        "odds_snapshot_sha256=sha(secret), inputs_sha256=sha(inputs), seed=0, "
        "odds_bytes=secret, inputs_bytes=inputs, agent_id=sys.argv[3], "
        "agent_token=sys.argv[4], code_sha256=D._code_pin('NFL'), "
        "commit_sha=D._head_commit())\n"
        "kept = {key: got.get(key) for key in ("
        "'agent_id','duplicate','request_key','result_sha256','projections',"
        "'official_counted','approved_stake_u','card','hold_reasons','persisted','status')}\n"
        "sys.stdout.write(json.dumps(kept, sort_keys=True, separators=(',', ':'), allow_nan=False))\n"
    )
    return [sys.executable, "-c", script, str(checkout), str(home), agent_id, token], env


def _start(checkout: Path, agent_id: str, home: Path) -> subprocess.Popen:
    command, env = _command(checkout, agent_id, home)
    return subprocess.Popen(
        command, cwd=str(checkout), env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )


def _run(checkout: Path, agent_id: str, home: Path) -> subprocess.CompletedProcess:
    command, env = _command(checkout, agent_id, home)
    return subprocess.run(
        command, cwd=str(checkout), env=env, capture_output=True, text=True, timeout=120, check=False,
    )


class Replay(unittest.TestCase):
    def test_isolated_home_reuses_one_receipt(self):
        self.assertNotEqual(PINNED_DISPATCHER_RESULT_SHA256, CBB_CARD_SHA256)
        self.assertNotEqual(PINNED_DISPATCHER_RESULT_SHA256, CBB_CANONICAL_SHA256)
        before = _snapshot(_operator_store())
        home = Path(tempfile.mkdtemp(prefix="se-replay-home-"))
        store = home / ".local" / "share" / "sportsedge" / "runit"
        parents = []
        try:
            for name in ("registry", "anchor"):
                path = store / name
                path.mkdir(parents=True, mode=0o700)
                os.chmod(path, 0o700)
            self.assertFalse(str(store).startswith(str(_operator_store())))
            checkouts = []
            for label in ("a-", "b-"):
                parent = Path(tempfile.mkdtemp(prefix="se-replay-" + label))
                parents.append(parent)
                checkout = parent / "checkout"
                made = subprocess.run(
                    ["git", "-C", str(ROOT), "worktree", "add", "--detach", str(checkout), "HEAD"],
                    capture_output=True, text=True, check=False,
                )
                self.assertEqual(made.returncode, 0, made.stderr)
                shutil.copyfile(
                    ROOT / "sportsedge" / "runit" / "dispatch.py",
                    checkout / "sportsedge" / "runit" / "dispatch.py",
                )
                _share(checkout)
                checkouts.append(checkout)
            grok_proc = _start(checkouts[0], "grok-build", home)
            muse_proc = _start(checkouts[1], "muse", home)
            grok_out, grok_err = grok_proc.communicate(timeout=120)
            muse_out, muse_err = muse_proc.communicate(timeout=120)
            grok = subprocess.CompletedProcess([], grok_proc.returncode, grok_out, grok_err)
            muse = subprocess.CompletedProcess([], muse_proc.returncode, muse_out, muse_err)
            chat = _run(checkouts[0], "chatgpt", home)
            stranger = _run(checkouts[1], "stranger", home)
            for proc, label in ((grok, "grok"), (muse, "muse"), (chat, "chat"), (stranger, "stranger")):
                self.assertEqual(proc.returncode, 0, label + " " + proc.stderr)
            grok_body = json.loads(grok.stdout)
            muse_body = json.loads(muse.stdout)
            chat_body = json.loads(chat.stdout)
            stranger_body = json.loads(stranger.stdout)
            self.assertEqual(len([body for body in (grok_body, muse_body) if not body["duplicate"]]), 1)
            self.assertEqual(len([body for body in (grok_body, muse_body) if body["duplicate"]]), 1)
            for body in (grok_body, muse_body, chat_body):
                self.assertEqual(body["result_sha256"], PINNED_DISPATCHER_RESULT_SHA256)
                self.assertEqual(body["projections"], {"ARI@SEA": [20.0, 17.0]})
                self.assertEqual(body["official_counted"], 0)
                self.assertEqual(body["approved_stake_u"], 0)
                self.assertIsNone(body["card"])
            self.assertTrue(chat_body["duplicate"])
            self.assertEqual(chat_body["request_key"], grok_body["request_key"])
            self.assertIn("UNAUTHORIZED_AGENT", stranger_body["hold_reasons"])
            self.assertFalse(stranger_body["persisted"])
            secret = SECRET.decode()
            for proc in (grok, muse, chat, stranger):
                self.assertNotIn(secret, proc.stdout)
            rows = [json.loads(line) for line in (store / "registry" / "audit.jsonl").read_text().splitlines() if line]
            self.assertEqual(len([row for row in rows if row["kind"] == "STORED"]), 1)
            self.assertEqual(_snapshot(_operator_store()), before)
        finally:
            for parent in parents:
                checkout = parent / "checkout"
                subprocess.run(
                    ["git", "-C", str(ROOT), "worktree", "remove", "--force", str(checkout)],
                    capture_output=True, text=True, check=False,
                )
                shutil.rmtree(parent, ignore_errors=True)
            shutil.rmtree(home, ignore_errors=True)
            self.assertEqual(_snapshot(_operator_store()), before)


if __name__ == "__main__":
    unittest.main()
