"""Replay one NFL receipt as a disposable OS user. PAPER / 0u.

The children are a different uid from this process. Their store is that
user's home. This test never creates, clears, or restores the real
registry. grok-build and muse run at the same time. One of them stores.
chatgpt reuses that receipt. A stranger is refused.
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


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _real_store() -> Path:
    return Path(pwd.getpwuid(os.getuid()).pw_dir) / ".local" / "share" / "sportsedge" / "runit"


def _snapshot(root: Path):
    """Read-only. A missing store is None. This does not create it."""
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


def _command(checkout: Path, agent_id: str, uid: int, home: Path):
    env = os.environ.copy()
    env["HOME"] = str(home)
    env["SPORTSEDGE_RECEIPT_KEY"] = "test-only-receipt-key"
    env["SPORTSEDGE_AGENT_TOKENS"] = json.dumps(TOKENS)
    env["SPORTSEDGE_REPLAY"] = "1"
    env.pop("SPORTSEDGE_ANCHOR_DIR", None)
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
        "kept = {key: got.get(key) for key in ("
        "'agent_id','duplicate','request_key','result_sha256','projections',"
        "'official_counted','approved_stake_u','card','hold_reasons','persisted','status')}\n"
        "sys.stdout.write(json.dumps(kept, sort_keys=True, separators=(',', ':'), allow_nan=False))\n"
    )
    return (
        [
            "unshare", "--user", f"--map-user={uid}", f"--map-group={uid}", "--",
            sys.executable, "-c", script, str(checkout), agent_id, token,
        ],
        env,
    )


def _process(checkout: Path, agent_id: str, uid: int, home: Path) -> subprocess.CompletedProcess:
    command, env = _command(checkout, agent_id, uid, home)
    return subprocess.run(
        command, cwd=str(checkout), env=env, capture_output=True, text=True, timeout=120, check=False,
    )


def _start(checkout: Path, agent_id: str, uid: int, home: Path) -> subprocess.Popen:
    command, env = _command(checkout, agent_id, uid, home)
    return subprocess.Popen(
        command, cwd=str(checkout), env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )


class Replay(unittest.TestCase):
    def test_disposable_user_reuses_one_receipt_and_leaves_the_real_store(self):
        self.assertNotEqual(PINNED_DISPATCHER_RESULT_SHA256, CBB_CARD_SHA256)
        self.assertNotEqual(PINNED_DISPATCHER_RESULT_SHA256, CBB_CANONICAL_SHA256)
        real = _real_store()
        before = _snapshot(real)
        name = "sereplay" + hashlib.sha256(os.urandom(8)).hexdigest()[:8]
        uid = 2481
        home = Path("/tmp") / ("se-id-" + name)
        passwd_line = f"{name}:x:{uid}:{uid}::{home}:/bin/sh\n"
        group_line = f"{name}:x:{uid}:\n"
        parents = []
        added = False
        try:
            home.mkdir(mode=0o755)
            with Path("/etc/passwd").open("a", encoding="utf-8") as handle:
                handle.write(passwd_line)
            with Path("/etc/group").open("a", encoding="utf-8") as handle:
                handle.write(group_line)
            added = True
            ident = pwd.getpwnam(name)
            self.assertEqual(ident.pw_uid, uid)
            self.assertNotEqual(ident.pw_dir, pwd.getpwuid(os.getuid()).pw_dir)
            store = home / ".local" / "share" / "sportsedge" / "runit"
            for path in (
                home / ".local",
                home / ".local" / "share",
                home / ".local" / "share" / "sportsedge",
                store,
                store / "registry",
                store / "anchor",
            ):
                path.mkdir(mode=0o700)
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
                _share(checkout)
                checkouts.append(checkout)
            grok_proc = _start(checkouts[0], "grok-build", uid, home)
            muse_proc = _start(checkouts[1], "muse", uid, home)
            grok_out, grok_err = grok_proc.communicate(timeout=120)
            muse_out, muse_err = muse_proc.communicate(timeout=120)
            grok = subprocess.CompletedProcess(args=[], returncode=grok_proc.returncode, stdout=grok_out, stderr=grok_err)
            muse = subprocess.CompletedProcess(args=[], returncode=muse_proc.returncode, stdout=muse_out, stderr=muse_err)
            chat = _process(checkouts[0], "chatgpt", uid, home)
            stranger = _process(checkouts[1], "stranger", uid, home)
            for proc, label in ((grok, "grok"), (muse, "muse"), (chat, "chat"), (stranger, "stranger")):
                self.assertEqual(proc.returncode, 0, label + " " + proc.stderr)
            grok_body = json.loads(grok.stdout)
            muse_body = json.loads(muse.stdout)
            chat_body = json.loads(chat.stdout)
            stranger_body = json.loads(stranger.stdout)
            stored_bodies = [body for body in (grok_body, muse_body) if not body["duplicate"]]
            reused_bodies = [body for body in (grok_body, muse_body) if body["duplicate"]]
            self.assertEqual(len(stored_bodies), 1)
            self.assertEqual(len(reused_bodies), 1)
            for body in (grok_body, muse_body, chat_body):
                self.assertEqual(body["result_sha256"], PINNED_DISPATCHER_RESULT_SHA256)
                self.assertEqual(body["projections"], {"ARI@SEA": [20.0, 17.0]})
                self.assertEqual(body["official_counted"], 0)
                self.assertEqual(body["approved_stake_u"], 0)
                self.assertIsNone(body["card"])
                self.assertNotIn("UNAUTHORIZED_AGENT", body.get("hold_reasons") or [])
            self.assertTrue(chat_body["duplicate"])
            self.assertEqual(chat_body["request_key"], grok_body["request_key"])
            self.assertIn("UNAUTHORIZED_AGENT", stranger_body["hold_reasons"])
            self.assertFalse(stranger_body["persisted"])
            secret = SECRET.decode()
            for proc in (grok, muse, chat, stranger):
                self.assertNotIn(secret, proc.stdout)
            rows = [
                json.loads(line)
                for line in (store / "registry" / "audit.jsonl").read_text().splitlines()
                if line
            ]
            stored = [row for row in rows if row["kind"] == "STORED"]
            self.assertEqual(len(stored), 1)
            self.assertEqual(_snapshot(real), before)
            self.assertFalse(real.exists()) if before is None else self.assertTrue(real.exists())
        finally:
            for parent in parents:
                checkout = parent / "checkout"
                subprocess.run(
                    ["git", "-C", str(ROOT), "worktree", "remove", "--force", str(checkout)],
                    capture_output=True, text=True, check=False,
                )
                shutil.rmtree(parent, ignore_errors=True)
            if added:
                for path, line in ((Path("/etc/passwd"), passwd_line), (Path("/etc/group"), group_line)):
                    text = path.read_text(encoding="utf-8")
                    path.write_text(text.replace(line, "", 1), encoding="utf-8")
            if home.exists():
                shutil.rmtree(home, ignore_errors=True)
            self.assertEqual(_snapshot(_real_store()), before)


if __name__ == "__main__":
    unittest.main()
