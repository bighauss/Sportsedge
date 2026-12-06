"""Independently timestamped SHA-256 receipts for private evidence files (captures, cards). PAPER / 0u.

Drive metadata alone is not cryptographic proof of what bytes existed when (owner review #57 c7448391705). This
publishes ONLY hashes (no prices, no rows) in a git commit, then takes the GitHub server's push time (repository
activity API) as the independent timestamp, exactly like `n2_enroll.py verify`:

  record --file PATH[=LABEL] ... --out RECEIPTS.json         # {label, sha256, bytes} per file; commit + push it
  verify --receipts RECEIPTS.json --repo-path P --commit SHA --repo OWNER/NAME --branch B --out POINTER.json
         -> a POINTER file (repo, branch, commit, path) with the server's answer at verify time, for convenience only

Owner review #57 c7448391705 / c7448530490 (RECEIPT-TRUST-01): a cached verify JSON is NEVER trusted. A file counts as
SHA_VERIFIED_BEFORE(t) iff verified_before() re-reads the committed receipts bytes from the git object store at the
pointer's full commit SHA AND the GitHub server's push activity for that (repo, branch, commit) shows a push strictly
before t. Anything else is METADATA_ONLY_UNVERIFIED, with the reason.
"""
import argparse, datetime as dt, hashlib, json, re, subprocess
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


def activity(repo, branch):
    return json.loads(subprocess.run(["gh", "api", f"repos/{repo}/activity?ref={branch}&per_page=100"],
                                     capture_output=True, text=True, check=True).stdout)


def authoritative(ptr, repo_dir, gh=None):
    """Re-derive a receipt from AUTHORITATIVE sources only: the committed receipts bytes in the git object store and
    the GitHub server's push activity for (repo, branch, commit). Nothing in a cached JSON is trusted except as a
    pointer. Returns (push_utc, set_of_sha256, None) or (None, set(), reason)."""
    for k in ("repo", "branch", "commit", "receipts"):
        if not isinstance(ptr.get(k), str) or not ptr[k]:
            return None, set(), f"POINTER_MISSING_{k.upper()}"
    if not re.fullmatch(r"[0-9a-f]{40}", ptr["commit"]):
        return None, set(), "POINTER_COMMIT_NOT_FULL_SHA"
    got = subprocess.run(["git", "-C", str(repo_dir), "cat-file", "-p", f"{ptr['commit']}:{ptr['receipts']}"],
                         capture_output=True)
    if got.returncode:
        return None, set(), "COMMITTED_RECEIPT_NOT_FOUND"
    try:
        rec = json.loads(got.stdout)
        shas = {f["sha256"] for f in rec["files"]}
    except (ValueError, KeyError, TypeError):
        return None, set(), "COMMITTED_RECEIPT_UNPARSEABLE"
    try:
        acts = (gh or activity)(ptr["repo"], ptr["branch"])
    except Exception:                                    # noqa: BLE001  (network / auth failure = unverified)
        return None, set(), "SERVER_ACTIVITY_UNAVAILABLE"
    pushes = [aware(x["timestamp"]) for x in acts if x.get("after") == ptr["commit"]
              and x.get("ref") == f"refs/heads/{ptr['branch']}"]
    if not pushes:
        return None, set(), "NO_SERVER_PUSH_RECEIPT"
    return min(pushes), shas, None


def verify(a, gh=None):
    """Writes a POINTER (repo, branch, commit, receipts path) plus what the server said at verify time. Consumers
    must call authoritative()/verified_before() themselves; the file is never trusted as proof on its own."""
    ptr = dict(repo=a.repo, branch=a.branch, commit=a.commit, receipts=a.repo_path)
    push, shas, why = authoritative(ptr, ".", gh)
    if not why and git_blob(a.receipts) != subprocess.run(["git", "rev-parse", f"{a.commit}:{a.repo_path}"],
                                                         capture_output=True, text=True).stdout.strip():
        why = "LOCAL_FILE_DIFFERS_FROM_COMMIT"
    out = dict(ptr, kind="SHA_RECEIPT_POINTER_UNTRUSTED_UNTIL_REVERIFIED", status_at_verify=why or "VERIFIED",
               push_utc_at_verify=push.isoformat() if push and not why else None)
    Path(a.out).write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps({k: out[k] for k in ("status_at_verify", "push_utc_at_verify")}, indent=1))
    return out


def verified_before(pointer_files, sha, t, repo_dir, gh=None):
    """Earliest AUTHORITATIVELY re-verified push time of sha strictly before t, else (None, reasons)."""
    best, reasons = None, []
    for f in pointer_files:
        try:
            ptr = json.loads(Path(f).read_text())
        except (OSError, ValueError):
            reasons.append("POINTER_UNREADABLE"); continue
        push, shas, why = authoritative(ptr, repo_dir, gh)
        if why:
            reasons.append(why); continue
        if sha in shas:
            if push < t:
                best = push if best is None or push < best else best
            else:
                reasons.append("PUSH_NOT_BEFORE_CUTOFF")
    return best, reasons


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
