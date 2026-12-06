"""Independently timestamped SHA-256 receipts for private evidence files (captures, cards). PAPER / 0u.

Drive metadata alone is not cryptographic proof of what bytes existed when (owner review #57 c7448391705). This
publishes ONLY hashes (no prices, no rows) in a git commit, then takes the GitHub server's push time (repository
activity API) as the independent timestamp, exactly like `n2_enroll.py verify`:

  record --file PATH[=LABEL] ... --out RECEIPTS.json         # {label, sha256, bytes} per file; commit + push it
  verify --receipts RECEIPTS.json --repo-path P --commit SHA --repo OWNER/NAME --branch B --out VERIFY.json
         -> push_utc only if the committed blob equals the local receipts file and the commit was pushed

A file counts as SHA_VERIFIED_BEFORE(t) iff its sha256 is in a verified receipts file whose push_utc < t
(`verified_before`). Anything else is METADATA_ONLY_UNVERIFIED.
"""
import argparse, datetime as dt, hashlib, json, subprocess
from pathlib import Path


def sha256(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def git_blob(p):
    b = Path(p).read_bytes()
    return hashlib.sha1(b"blob %d\0" % len(b) + b).hexdigest()


def aware(s):
    t = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
    if t.tzinfo is None:
        raise ValueError(f"timezone-naive time {s!r}")
    return t.astimezone(dt.timezone.utc)


def record(a):
    out = []
    for spec in a.file:
        p, _, label = spec.partition("=")
        out.append(dict(label=label or Path(p).name, sha256=sha256(p), bytes=Path(p).stat().st_size))
    Path(a.out).write_text(json.dumps(dict(kind="SHA256_RECEIPTS_NO_CONTENT", recorded_utc=dt.datetime.now(
        dt.timezone.utc).isoformat(), files=out), indent=1) + "\n")
    print(json.dumps(out, indent=1))


def verify(a, gh=None):
    blob = git_blob(a.receipts)
    tree = subprocess.run(["git", "rev-parse", f"{a.commit}:{a.repo_path}"], capture_output=True, text=True,
                          check=True).stdout.strip()
    acts = gh(a) if gh else json.loads(subprocess.run(
        ["gh", "api", f"repos/{a.repo}/activity?ref={a.branch}&per_page=100"], capture_output=True, text=True,
        check=True).stdout)
    pushes = [aware(x["timestamp"]) for x in acts if x.get("after") == a.commit]
    why = "BLOB_MISMATCH" if blob != tree else None if pushes else "NO_SERVER_PUSH_RECEIPT"
    rec = json.loads(Path(a.receipts).read_text())
    out = dict(receipts=a.repo_path, commit=a.commit, blob=blob, status=why or "VERIFIED",
               push_utc=min(pushes).isoformat() if pushes and not why else None,
               sha256=[f["sha256"] for f in rec["files"]] if not why else [])
    Path(a.out).write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps({k: out[k] for k in ("status", "push_utc")}, indent=1))
    return out


def verified_before(verify_files, sha, t):
    """Earliest verified push time for sha strictly before t, else None."""
    best = None
    for f in verify_files:
        v = json.loads(Path(f).read_text())
        if v.get("status") == "VERIFIED" and sha in v.get("sha256", []):
            p = aware(v["push_utc"])
            if p < t and (best is None or p < best):
                best = p
    return best


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("record"); r.add_argument("--file", action="append", required=True); r.add_argument("--out", required=True)
    v = sub.add_parser("verify")
    for k in ("--receipts", "--repo-path", "--commit", "--repo", "--branch", "--out"):
        v.add_argument(k, required=True)
    a = ap.parse_args(argv)
    record(a) if a.cmd == "record" else verify(a)


if __name__ == "__main__":
    main()
