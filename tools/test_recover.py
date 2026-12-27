import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import recover as R  # noqa: E402

REPO = Path(__file__).resolve().parents[1]


def test_verify_finds_missing_changed_and_extra(tmp_path):
    b = tmp_path / "b"
    (b / "sub").mkdir(parents=True)
    (b / "a").write_text("1")
    (b / "sub/c").write_text("2")
    m = tmp_path / "m.json"
    assert R.main(["snapshot", "--root", str(b), "--out", str(m)]) == 0
    assert R.main(["verify", "--root", str(b), "--manifest", str(m)]) == 0
    with pytest.raises(FileExistsError):
        R.main(["snapshot", "--root", str(b), "--out", str(m)])
    (b / "a").write_text("x")
    (b / "sub/c").unlink()
    (b / "new").write_text("3")
    r = R.verify(b, json.loads(m.read_text()))
    assert (r["missing"], r["changed"], r["extra"], r["ok"]) == (["sub/c"], ["a"], ["new"], False)


def git(repo, *a):
    return subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@invalid", "-c", "commit.gpgsign=false", *a],
                          check=True, capture_output=True, text=True).stdout.strip()


def test_patch_series_restores_the_same_tree(tmp_path):
    repo = tmp_path / "r"
    repo.mkdir()
    git(repo, "init", "-q")
    for i in range(3):
        (repo / "f").write_text("line\n" * (i + 1))
        git(repo, "add", "-A")
        git(repo, "commit", "-qm", f"c{i}")
    base, head, tree = git(repo, "rev-parse", "HEAD~2"), git(repo, "rev-parse", "HEAD"), git(repo, "rev-parse", "HEAD^{tree}")
    git(repo, "format-patch", "-q", base, "-o", str(tmp_path / "p"))
    r = R.patches(repo, base, tmp_path / "p", tmp_path / "w", tree)
    assert r["ok"] and r["tree_matches"] and r["patches"] == 2 and git(repo, "rev-parse", "HEAD") == head
    assert not R.patches(repo, base, tmp_path / "p", tmp_path / "w2", "0" * 40)["ok"]
    assert not R.patches(repo, head, tmp_path / "p", tmp_path / "w3")["ok"]          # wrong base


def plan(tmp_path, body, inputs=None, outputs=None):
    (tmp_path / "repo").mkdir(exist_ok=True)
    (tmp_path / "in").mkdir(exist_ok=True)
    (tmp_path / "repo/s.py").write_text(body)
    return {"steps": [{"name": "s", "script": "s.py", "args": ["{in}", "{out}"], "inputs": inputs or {}, "outputs": outputs or {"o": None}}]}


def run(tmp_path, p, name="out"):
    return R.rebuild(p, tmp_path / "repo", tmp_path / "in", tmp_path / name)["steps"][0]


COPY = "import sys,pathlib as P;P.Path(sys.argv[2],'o').write_text(P.Path(sys.argv[1],'i').read_text().upper())"


def test_rebuild_pins_inputs_and_outputs(tmp_path):
    p = plan(tmp_path, COPY)
    (tmp_path / "in/i").write_text("abc")
    want = R.hashlib.sha256(b"ABC").hexdigest()
    p["steps"][0].update(inputs={"i": R.sha(tmp_path / "in/i")}, outputs={"o": want})
    assert run(tmp_path, p, "o1")["state"] == "REBUILT"
    p["steps"][0]["outputs"] = {"o": None}
    assert run(tmp_path, p, "o2")["state"] == "UNPINNED"
    p["steps"][0]["outputs"] = {"o": "0" * 64}
    assert run(tmp_path, p, "o3")["state"] == "OUTPUT_NOT_REPRODUCED"
    (tmp_path / "in/i").write_text("other")
    assert run(tmp_path, p, "o4") == {"name": "s", "state": "INPUTS_NOT_PINNED", "outputs": {}, "inputs": {"i": "CHANGED"}}
    assert not (tmp_path / "o4/o").exists()


def test_steps_have_no_network_no_tokens_and_stay_in_the_repo(tmp_path, monkeypatch):
    monkeypatch.setenv("GH_TOKEN", "x")
    body = ("import os,sys,urllib.request\nassert 'GH_TOKEN' not in os.environ\n"
            "try: urllib.request.urlopen('http://example.invalid', timeout=5)\nexcept Exception: open(sys.argv[2]+'/o','w').write('blocked')")
    assert run(tmp_path, plan(tmp_path, body))["outputs"] == {"o": "UNPINNED"}
    p = plan(tmp_path, "")
    p["steps"][0]["script"] = "../evil.py"
    with pytest.raises(SystemExit, match="PATH_ESCAPES"):
        run(tmp_path, p, "o5")


def test_committed_plan_reproduces(tmp_path):
    p = json.loads((REPO / "docs/recovery/rebuild_plan.json").read_text())
    assert R.rebuild(p, REPO, tmp_path, tmp_path / "out")["ok"]


def test_tool_has_no_upload_or_push():
    text = Path(R.__file__).read_text()
    assert '"push"' not in text and "urllib" not in text and "requests" not in text
