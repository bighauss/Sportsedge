"""Replay one NFL receipt in an isolated home. PAPER / 0u.

The children patch the password lookup to a temporary directory and
refuse to open or list the operator runit store. This file does not
read that store. grok-build and muse start together. One receipt is
stored. chatgpt reuses it. A stranger is refused. Both checkouts are
clean detached HEAD commits. Working-tree files are not copied in.
"""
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
PINNED_DISPATCHER_RESULT_SHA256 = "b00c24fabf515e240692df73310476766a541625ac8c42b0567f0dc812716123"
CBB_CARD_SHA256 = "d4a52585f925270f1022ec2a34c999e7e51288705e89105d7b7baf8201a19680"
CBB_CANONICAL_SHA256 = "50c348302f9b5301e4a8f37a0ac3f035705db031ff76fa767328bf73f62f45f6"
ROOT = Path(__file__).resolve().parents[2]
KEPT = (
    "agent_id", "duplicate", "request_key", "result_sha256", "projections",
    "official_counted", "approved_stake_u", "card", "hold_reasons", "persisted",
    "status", "commit_sha",
)


def _operator_prefix() -> str:
    """Path string only. Do not list or read this directory."""
    home = pwd.getpwuid(os.getuid()).pw_dir
    return os.path.abspath(os.path.join(home, ".local", "share", "sportsedge", "runit"))


def _git(checkout: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", "-C", str(checkout), *args],
        capture_output=True, text=True, check=False,
    )


def _command(checkout: Path, agent_id: str, home: Path):
    env = os.environ.copy()
    env["SPORTSEDGE_RECEIPT_KEY"] = "test-only-receipt-key"
    env["SPORTSEDGE_AGENT_TOKENS"] = json.dumps(TOKENS)
    env["SPORTSEDGE_REPLAY"] = "1"
    env.pop("SPORTSEDGE_ANCHOR_DIR", None)
    env.pop("HOME", None)
    env["PYTHONPATH"] = str(checkout)
    token = TOKENS.get(agent_id, "not-a-token")
    kept = ",".join(repr(key) for key in KEPT)
    script = (
        "import io,json,os,pathlib,pwd,sys\n"
        "real_home = pwd.getpwuid(os.getuid()).pw_dir\n"
        "forbidden = os.path.abspath(os.path.join(real_home, '.local', 'share', 'sportsedge', 'runit'))\n"
        "def blocked(path):\n"
        "    if isinstance(path, int):\n"
        "        return False\n"
        "    try:\n"
        "        raw = os.path.abspath(os.fspath(path))\n"
        "    except (TypeError, ValueError):\n"
        "        return False\n"
        "    return raw == forbidden or raw.startswith(forbidden + os.sep)\n"
        "real_open = io.open\n"
        "def guard_open(file, *args, **kwargs):\n"
        "    if blocked(file):\n"
        "        raise PermissionError('OPERATOR_STORE_BLOCKED')\n"
        "    return real_open(file, *args, **kwargs)\n"
        "io.open = guard_open\n"
        "pathlib._NormalAccessor.open = staticmethod(guard_open)\n"
        "real_scan = os.scandir\n"
        "def guard_scan(path='.'):\n"
        "    if blocked(path):\n"
        "        raise PermissionError('OPERATOR_STORE_BLOCKED')\n"
        "    return real_scan(path)\n"
        "os.scandir = guard_scan\n"
        "real_list = os.listdir\n"
        "def guard_list(path='.'):\n"
        "    if blocked(path):\n"
        "        raise PermissionError('OPERATOR_STORE_BLOCKED')\n"
        "    return real_list(path)\n"
        "os.listdir = guard_list\n"
        "try:\n"
        "    guard_open(os.path.join(forbidden, 'audit.jsonl'), 'rb')\n"
        "except PermissionError as exc:\n"
        "    if 'OPERATOR_STORE_BLOCKED' not in str(exc):\n"
        "        raise\n"
        "else:\n"
        "    raise SystemExit('guard failed open')\n"
        "try:\n"
        "    guard_scan(forbidden)\n"
        "except PermissionError as exc:\n"
        "    if 'OPERATOR_STORE_BLOCKED' not in str(exc):\n"
        "        raise\n"
        "else:\n"
        "    raise SystemExit('guard failed scan')\n"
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
        f"kept = {{key: got.get(key) for key in ({kept})}}\n"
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
        home = Path(tempfile.mkdtemp(prefix="se-replay-home-"))
        store = home / ".local" / "share" / "sportsedge" / "runit"
        sentinel_root = Path(tempfile.mkdtemp(prefix="se-replay-sentinel-"))
        canary = sentinel_root / "canary"
        canary.write_bytes(b"sentinel-not-the-operator-store")
        parents = []
        try:
            self.assertFalse(str(store).startswith(_operator_prefix()))
            self.assertFalse(str(sentinel_root).startswith(_operator_prefix()))
            for name in ("registry", "anchor"):
                path = store / name
                path.mkdir(parents=True, mode=0o700)
                os.chmod(path, 0o700)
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
                status = _git(checkout, "status", "--porcelain")
                self.assertEqual(status.returncode, 0, status.stderr)
                self.assertEqual(status.stdout, "")
                head = _git(checkout, "rev-parse", "HEAD")
                root_head = _git(ROOT, "rev-parse", "HEAD")
                self.assertEqual(head.stdout.strip(), root_head.stdout.strip())
                blob = _git(checkout, "rev-parse", "HEAD:sportsedge/runit/dispatch.py")
                hashed = _git(checkout, "hash-object", "sportsedge/runit/dispatch.py")
                self.assertEqual(blob.stdout.strip(), hashed.stdout.strip())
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
            head = _git(checkouts[0], "rev-parse", "HEAD").stdout.strip()
            for body in (grok_body, muse_body, chat_body):
                self.assertEqual(body["result_sha256"], PINNED_DISPATCHER_RESULT_SHA256)
                self.assertEqual(body["projections"], {"ARI@SEA": [20.0, 17.0]})
                self.assertEqual(body["official_counted"], 0)
                self.assertEqual(body["approved_stake_u"], 0)
                self.assertIsNone(body["card"])
                self.assertEqual(body["commit_sha"], head)
            self.assertTrue(chat_body["duplicate"])
            self.assertEqual(chat_body["request_key"], grok_body["request_key"])
            self.assertIn("UNAUTHORIZED_AGENT", stranger_body["hold_reasons"])
            self.assertFalse(stranger_body["persisted"])
            secret = SECRET.decode()
            for proc in (grok, muse, chat, stranger):
                self.assertNotIn(secret, proc.stdout)
            rows = [json.loads(line) for line in (store / "registry" / "audit.jsonl").read_text().splitlines() if line]
            self.assertEqual(len([row for row in rows if row["kind"] == "STORED"]), 1)
            self.assertEqual(canary.read_bytes(), b"sentinel-not-the-operator-store")
        finally:
            for parent in parents:
                checkout = parent / "checkout"
                subprocess.run(
                    ["git", "-C", str(ROOT), "worktree", "remove", "--force", str(checkout)],
                    capture_output=True, text=True, check=False,
                )
                shutil.rmtree(parent, ignore_errors=True)
            shutil.rmtree(home, ignore_errors=True)
            self.assertEqual(canary.read_bytes(), b"sentinel-not-the-operator-store")
            shutil.rmtree(sentinel_root, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
