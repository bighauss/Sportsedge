"""SHA-256 receipts posted by capture jobs as #57 issue comments (capture owner's four rules, #57). PAPER / 0u.

A capture job posts, at capture time, one line per file: file name, Drive file ID, byte count, lowercase SHA-256.
A comment counts as a receipt for a file strictly before time t only if ALL hold, re-checked from the GitHub API
every time (nothing cached is trusted):
  - the comment exists at repos/{repo}/issues/comments/{id} and belongs to the named issue;
  - its author login is in the caller's allowed list (and, if given, it was posted via the allowed GitHub App);
  - it was never edited: updated_at == created_at (rule 3; any later update fails closed);
  - one line of its body contains the file's lowercase SHA-256, its exact byte count and its Drive file ID;
  - GitHub's created_at is strictly before t (rule 4).
Author/app: every #57 post shows the owner's login; the GitHub App differs per poster (capture owner: meta-muse-ai;
this lane: claude-github-mcp-connector). Require --app meta-muse-ai so only capture-job posts count.

  check --comment REPO#ISSUE:COMMENT_ID ... --file PATH --drive-id ID --before ISO --author LOGIN [--app SLUG]
"""
import argparse, datetime as dt, hashlib, json, re, subprocess, sys
from pathlib import Path


def aware(s):
    t = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
    if t.tzinfo is None:
        raise ValueError(f"timezone-naive time {s!r}")
    return t.astimezone(dt.timezone.utc)


def fetch(repo, comment_id):
    return json.loads(subprocess.run(["gh", "api", f"repos/{repo}/issues/comments/{comment_id}"],
                                     capture_output=True, text=True, check=True).stdout)


def parse_ref(ref):
    m = re.fullmatch(r"([\w.-]+/[\w.-]+)#(\d+):(\d+)", ref)
    if not m:
        raise ValueError(f"comment ref must be OWNER/REPO#ISSUE:COMMENT_ID, got {ref!r}")
    return m.group(1), int(m.group(2)), int(m.group(3))


def line_matches(body, sha, nbytes, drive_id):
    for line in body.splitlines():
        if (re.search(rf"(?<![0-9a-fA-F]){sha}(?![0-9a-fA-F])", line)
                and re.search(rf"(?<![\w-]){re.escape(drive_id)}(?![\w-])", line)
                and re.search(rf"(?<![\d.])(?<!\d,){nbytes}(?![\d.])(?![,.]\d)", line)):
            return True
    return False


def check(ref, sha, nbytes, drive_id, t, authors, app=None, get=None):
    """(created_at, None) if the comment is a valid receipt strictly before t, else (None, reason)."""
    if not re.fullmatch(r"[0-9a-f]{64}", sha or ""):
        return None, "SHA_NOT_LOWERCASE_HEX"
    if not authors:
        return None, "NO_ALLOWED_AUTHOR_GIVEN"
    try:
        repo, issue, cid = parse_ref(ref)
    except ValueError:
        return None, "BAD_COMMENT_REF"
    try:
        c = (get or fetch)(repo, cid)
    except Exception:                                    # noqa: BLE001  (network / auth / 404 = unverified)
        return None, "COMMENT_UNAVAILABLE"
    if c.get("id") != cid or not str(c.get("issue_url", "")).endswith(f"/repos/{repo}/issues/{issue}"):
        return None, "COMMENT_NOT_ON_ISSUE"
    if (c.get("user") or {}).get("login") not in authors:
        return None, "AUTHOR_NOT_ALLOWED"
    if app and (c.get("performed_via_github_app") or {}).get("slug") != app:
        return None, "APP_NOT_ALLOWED"
    try:
        created, updated = aware(c["created_at"]), aware(c["updated_at"])
    except (KeyError, TypeError, ValueError):
        return None, "COMMENT_TIMES_UNREADABLE"
    if updated != created:
        return None, "COMMENT_EDITED"
    if not line_matches(c.get("body") or "", sha, nbytes, drive_id):
        return None, "HASH_SIZE_ID_NOT_IN_ONE_LINE"
    if not created < t:
        return None, "POSTED_NOT_BEFORE_CUTOFF"
    return created, None


def verified_before(refs, sha, nbytes, drive_id, t, authors, app=None, get=None):
    best, reasons = None, []
    for ref in refs:
        p, why = check(ref, sha, nbytes, drive_id, t, authors, app, get)
        if why:
            reasons.append(why)
        elif best is None or p < best:
            best = p
    return best, reasons


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check")
    c.add_argument("--comment", action="append", required=True); c.add_argument("--file", required=True)
    c.add_argument("--drive-id", required=True); c.add_argument("--before", required=True)
    c.add_argument("--author", action="append", required=True); c.add_argument("--app")
    a = ap.parse_args(argv)
    b = Path(a.file).read_bytes()
    p, why = verified_before(a.comment, hashlib.sha256(b).hexdigest(), len(b), a.drive_id, aware(a.before),
                             a.author, a.app)
    print(json.dumps(dict(status="COMMENT_RECEIPT_BEFORE_CUTOFF" if p else "METADATA_ONLY_UNVERIFIED",
                          posted_utc=p.isoformat() if p else None, reasons=sorted(set(why))), indent=1))
    return 0 if p else 1


if __name__ == "__main__":
    sys.exit(main())
