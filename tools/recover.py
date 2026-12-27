"""Check a local backup and rebuild outputs from pinned inputs. PAPER / 0u. Never pushes or uploads.

  snapshot --root DIR --out FILE       sha256 of every file under DIR
  verify   --root DIR --manifest FILE  missing, changed and extra files; exit 1 on missing or changed
  patches  --repo DIR --base REF --patches DIR --into NEWDIR [--expect-tree SHA]
                                       replay a patch series in a new worktree and compare the tree
  rebuild  --plan FILE --repo DIR --inputs DIR --out NEWDIR
                                       check input hashes, run each step, check output hashes

A plan is {"steps": [{"name", "script", "args", "inputs": {file: sha256}, "outputs": {file: sha256}}]}.
`script` is a python file inside the repo; {in} and {out} in args become the two folders. An output
hash of null is reported as UNPINNED, never as a match. Steps run with proxies pointed at a closed
port and tokens removed, so a step that tries the network fails instead of fetching new data.
See docs/recovery/RUNBOOK.md.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def snapshot(root):
    root = Path(root)
    if not root.is_dir():
        raise SystemExit("ROOT_MISSING")
    return {"schema": "sportsedge-backup-v1",
            "files": {p.relative_to(root).as_posix(): {"sha256": sha(p), "bytes": p.stat().st_size}
                      for p in sorted(root.rglob("*")) if p.is_file() and not p.is_symlink() and ".git" not in p.parts}}


def verify(root, manifest):
    want, have = manifest["files"], snapshot(root)["files"]
    if manifest.get("schema") != "sportsedge-backup-v1" or not want:
        raise SystemExit("MANIFEST_INVALID")
    out = {"checked": len(want), "missing": sorted(set(want) - set(have)), "extra": sorted(set(have) - set(want)),
           "changed": sorted(k for k in set(want) & set(have) if want[k]["sha256"] != have[k]["sha256"])}
    out["ok"] = not out["missing"] and not out["changed"]
    return out


def _git(repo, *args, **kw):
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True, **kw).stdout.strip()


def patches(repo, base, folder, into, expect_tree=None):
    """Replay on a detached worktree. The caller's branches are not touched."""
    series = sorted(Path(folder).glob("*.patch"))
    if not series or Path(into).exists():
        raise SystemExit("NO_PATCHES" if not series else "INTO_MUST_BE_NEW")
    _git(repo, "worktree", "add", "--detach", str(into), base)
    who = {**os.environ, "GIT_COMMITTER_NAME": "recovery-check", "GIT_COMMITTER_EMAIL": "recovery@invalid"}
    try:
        _git(into, "am", "--no-gpg-sign", *map(str, (p.resolve() for p in series)), env=who)
    except subprocess.CalledProcessError as e:
        return {"ok": False, "patches": len(series), "error": (e.stderr or e.stdout).strip().splitlines()[:3]}
    tree = _git(into, "rev-parse", "HEAD^{tree}")
    return {"ok": expect_tree in (None, tree), "patches": len(series), "tree": tree,
            "tree_matches": None if expect_tree is None else tree == expect_tree}


def _inside(root, name):
    p = (Path(root) / name).resolve()
    if not p.is_relative_to(Path(root).resolve()):
        raise SystemExit("PATH_ESCAPES:" + str(name))
    return p


def rebuild(plan, repo, inputs, out):
    out = Path(out)
    if out.exists():
        raise SystemExit("OUT_MUST_BE_NEW")
    out.mkdir(parents=True)
    env = {k: v for k, v in os.environ.items() if not any(x in k.upper() for x in ("TOKEN", "SECRET", "KEY", "PASSWORD"))}
    env.update({k: "http://127.0.0.1:9" for k in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy")},
               NO_PROXY="", no_proxy="", GIT_TERMINAL_PROMPT="0", PYTHONHASHSEED="0", PYTHONPATH=str(Path(repo).resolve()))
    results = []
    for step in plan["steps"]:
        r = {"name": step["name"], "state": "REBUILT", "outputs": {}}
        results.append(r)
        bad = {f: "MISSING" if not _inside(inputs, f).is_file() else "CHANGED" for f, want in step.get("inputs", {}).items()
               if not _inside(inputs, f).is_file() or sha(_inside(inputs, f)) != want}
        if bad:
            r.update(state="INPUTS_NOT_PINNED", inputs=bad)     # never rebuilt from other bytes
            continue
        script = _inside(repo, step["script"])
        args = [a.replace("{in}", str(Path(inputs).resolve())).replace("{out}", str(out.resolve())) for a in step.get("args", [])]
        run = subprocess.run([sys.executable, str(script), *args], cwd=repo, env=env, capture_output=True, text=True,
                             timeout=step.get("timeout", 600))
        if run.returncode:
            r.update(state="STEP_FAILED", error=run.stderr.strip().splitlines()[-1:])
            continue
        for f, want in step["outputs"].items():
            p = _inside(out, f)
            r["outputs"][f] = "NOT_WRITTEN" if not p.is_file() else "UNPINNED" if want is None else \
                "MATCH" if sha(p) == want else "DIFFERENT"
        if any(v != "MATCH" for v in r["outputs"].values()) or not r["outputs"]:
            r["state"] = "OUTPUT_NOT_REPRODUCED" if set(r["outputs"].values()) - {"MATCH", "UNPINNED"} or not r["outputs"] else "UNPINNED"
    return {"ok": all(r["state"] == "REBUILT" for r in results), "steps": results}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, opts in (("snapshot", ("root", "out")), ("verify", ("root", "manifest")),
                       ("patches", ("repo", "base", "patches", "into")), ("rebuild", ("plan", "repo", "inputs", "out"))):
        p = sub.add_parser(name)
        for o in opts:
            p.add_argument("--" + o, required=True)
        if name == "patches":
            p.add_argument("--expect-tree")
    a = ap.parse_args(argv)
    if a.cmd == "snapshot":
        got = snapshot(a.root)
        with open(a.out, "x") as f:                       # a manifest is evidence: never overwritten
            json.dump(got, f, indent=1, sort_keys=True)
        out = {"ok": bool(got["files"]), "files": len(got["files"]), "manifest_sha256": sha(a.out)}
    elif a.cmd == "verify":
        out = verify(a.root, json.loads(Path(a.manifest).read_text()))
    elif a.cmd == "patches":
        out = patches(a.repo, a.base, a.patches, a.into, a.expect_tree)
    else:
        out = rebuild(json.loads(Path(a.plan).read_text()), a.repo, a.inputs, a.out)
    print(json.dumps(out, indent=1))
    return 0 if out["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
