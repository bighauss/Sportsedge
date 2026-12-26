"""Frozen-input integrity checks for the CBB daily job (fresh session each morning). PAPER / 0u.

The daily job runs in a NEW cloud session each morning, so nothing from an earlier day is on local disk. Original
inputs (Torvik snapshot CSV, ESPN slate JSON, Torvik receipt, DK morning capture, per-row grade files) live in the
owner's PRIVATE Google Drive folder; only hashes, receipts and aggregates are committed to the public repo. Before any
pricing or grading, every file fetched back from Drive is checked here against what was committed (and pushed) at
capture time. Any mismatch fails closed: the date is not graded. Missed pregame snapshots are never rebuilt from newer
data (nothing in this file fetches anything except GitHub push activity).

  manifest        --date D --csv C --slate S --receipt R --out M.json
                  hashes of the three snapshot files (no content); commit M.json next to the receipt
  verify-snapshot --date D --csv C --slate S --receipt R --repo-dir G --commit SHA --receipt-path P
                  --manifest-path MP --repo OWNER/NAME --branch B
                  Drive copies vs committed receipt + manifest; pre_tip; server push time of the commit
  reorient-finals --slate S --final F --out F2.json
                  amendment R1 (owner go Dec 19, prospective from the 2026-12-19 slate): for events that are
                  neutral-site in BOTH files and whose two teams are the same but the home/away labels were later
                  swapped, restore the pregame labels. Only the `homeAway` field moves; each team keeps its own
                  score and linescores. Nothing else in the file changes. Output: the finals file for the frozen
                  scorers, plus a census line of which ids were reoriented
  torvik-aggregate --rows GRADE.json --out AGG.json [--note TEXT]
                  public aggregate of a forward.py grade file (no prices; per-row file sha256 only)
  verify-fixtures --slate S --final F
                  fixture identity: each slate ESPN event id must reappear in the finals file with the same
                  home/away team ids and the same scheduled date. A pure home/away label swap of the same two
                  teams is reported (HOME_AWAY_SWAPPED), not failed: frozen scorers that match on orientation drop
                  such a game, which is outcome-independent; fixing that is a scorer amendment, not done here
"""
import argparse, datetime as dt, hashlib, json, re, subprocess, sys
from pathlib import Path


def sha(b):
    return hashlib.sha256(b).hexdigest()


def aware(s):
    t = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
    if t.tzinfo is None:
        raise ValueError(f"timezone-naive time {s!r}")
    return t.astimezone(dt.timezone.utc)


def manifest(date, csv, slate, receipt):
    files = {}
    for role, p in (("torvik_csv", csv), ("espn_slate", slate), ("torvik_receipt", receipt)):
        b = Path(p).read_bytes()
        files[role] = dict(name=Path(p).name, sha256=sha(b), bytes=len(b))
    return dict(kind="CBB_DAILY_SNAPSHOT_MANIFEST_HASHES_ONLY", slate_date_ct=date, files=files)


def git_show(repo_dir, commit, path):
    r = subprocess.run(["git", "-C", str(repo_dir), "cat-file", "-p", f"{commit}:{path}"], capture_output=True)
    return None if r.returncode else r.stdout


def activity(repo, branch):
    return json.loads(subprocess.run(["gh", "api", f"repos/{repo}/activity?ref={branch}&per_page=100"],
                                     capture_output=True, text=True, check=True).stdout)


def push_time(repo, branch, commit, gh=None):
    """Earliest server-recorded push whose new head is exactly `commit` (a later push that merely contains it does
    not count)."""
    try:
        acts = (gh or activity)(repo, branch)
    except Exception:                                    # noqa: BLE001  (network/auth failure = unverified)
        return None
    ts = [aware(a["timestamp"]) for a in acts if a.get("after") == commit and a.get("ref") == f"refs/heads/{branch}"]
    return min(ts) if ts else None


def verify_snapshot(a, gh=None):
    fails, notes = [], []
    if not re.fullmatch(r"[0-9a-f]{40}", a.commit or ""):
        return dict(status="FAIL", fails=["COMMIT_NOT_FULL_SHA"], notes=[])
    rb = Path(a.receipt).read_bytes()
    committed = git_show(a.repo_dir, a.commit, a.receipt_path)
    if committed is None:
        fails.append("COMMITTED_RECEIPT_NOT_FOUND")
    elif committed != rb:
        fails.append("RECEIPT_DIFFERS_FROM_COMMITTED_COPY")
    try:
        rec = json.loads(rb)
    except ValueError:
        return dict(status="FAIL", fails=fails + ["RECEIPT_UNPARSEABLE"], notes=[])
    cb = Path(a.csv).read_bytes()
    if sha(cb) != rec.get("sha256") or len(cb) != rec.get("bytes"):
        fails.append("TORVIK_CSV_HASH_MISMATCH")
    if rec.get("slate_date_ct") != a.date:
        fails.append("RECEIPT_DATE_MISMATCH")
    tip = rec.get("first_tip_utc")
    try:
        pre = bool(tip) and rec.get("pre_tip") is True and aware(rec["fetched_utc"]) < aware(tip)
    except (KeyError, ValueError):
        pre = False
    if not pre:
        fails.append("NOT_PRE_TIP")
    mb = git_show(a.repo_dir, a.commit, a.manifest_path) if a.manifest_path else None
    sb = Path(a.slate).read_bytes()
    if mb is None:
        notes.append("NO_COMMITTED_MANIFEST_SLATE_UNVERIFIED")   # snapshots taken before this tool existed
    else:
        try:
            m = json.loads(mb)["files"]
            if m["espn_slate"]["sha256"] != sha(sb):
                fails.append("ESPN_SLATE_HASH_MISMATCH")
            if m["torvik_csv"]["sha256"] != sha(cb):
                fails.append("MANIFEST_CSV_HASH_MISMATCH")
        except (ValueError, KeyError, TypeError):
            fails.append("MANIFEST_UNPARSEABLE")
    try:
        if len(json.loads(sb)["events"]) != rec.get("n_slate_games"):
            fails.append("SLATE_GAME_COUNT_MISMATCH")
    except (ValueError, KeyError, TypeError):
        fails.append("SLATE_UNPARSEABLE")
    pt = push_time(a.repo, a.branch, a.commit, gh)
    if pt is None:
        notes.append("NO_SERVER_PUSH_RECEIPT")
    elif tip and pt >= aware(tip):
        notes.append("RECEIPT_PUSHED_AFTER_FIRST_TIP")            # reported; counting rule stays the prereg's
    return dict(status="FAIL" if fails else "VERIFIED", fails=fails, notes=notes,
                push_utc=pt.isoformat() if pt else None, first_tip_utc=tip)


def _fixtures(path):
    out = {}
    for e in json.loads(Path(path).read_text())["events"]:
        c = e["competitions"][0]
        side = {x["homeAway"]: x["team"]["id"] for x in c["competitors"]}
        st = c["status"]["type"]
        out[e["id"]] = dict(home=side.get("home"), away=side.get("away"), day=e["date"][:10],
                            final=st.get("state") == "post" and bool(st.get("completed")))
    return out


def reorient_finals(slate, final):
    """R1: restore pregame home/away labels on neutral-site events whose labels ESPN swapped after the slate."""
    s = {e["id"]: e for e in json.loads(Path(slate).read_text())["events"]}
    doc = json.loads(Path(final).read_text())
    done, skipped = [], []
    for e in doc["events"]:
        g = s.get(e["id"])
        if g is None:
            continue
        pre = {x["homeAway"]: x["team"]["id"] for x in g["competitions"][0]["competitors"]}
        c = e["competitions"][0]
        post = {x["homeAway"]: x["team"]["id"] for x in c["competitors"]}
        if (post.get("home"), post.get("away")) != (pre.get("away"), pre.get("home")):
            continue
        if not (g["competitions"][0].get("neutralSite") is True and c.get("neutralSite") is True):
            skipped.append(e["id"]); continue           # a swap at a home venue is not repaired: it stays dropped
        for x in c["competitors"]:
            x["homeAway"] = "home" if x["homeAway"] == "away" else "away"
        done.append(e["id"])
    return doc, dict(amendment="R1", reoriented_event_ids=done, swapped_not_neutral_left_as_is=skipped)


def verify_fixtures(slate, final):
    s, f = _fixtures(slate), _fixtures(final)
    census, changed, swapped = {}, [], []
    for eid, g in s.items():
        h = f.get(eid)
        k = ("MISSING_IN_FINAL" if h is None else
             "HOME_AWAY_SWAPPED" if (h["home"], h["away"]) == (g["away"], g["home"]) else
             "TEAM_ID_CHANGED" if (h["home"], h["away"]) != (g["home"], g["away"]) else
             "DATE_CHANGED" if h["day"] != g["day"] else
             "NOT_FINAL" if not h["final"] else "MATCHED")
        census[k] = census.get(k, 0) + 1
        if k in ("TEAM_ID_CHANGED", "DATE_CHANGED"):
            changed.append(eid)
        elif k == "HOME_AWAY_SWAPPED":     # same two teams, labels flipped later (seen on a neutral-site game Dec 12)
            swapped.append(eid)
    extra = sorted(set(f) - set(s))
    return dict(status="FAIL" if changed else "VERIFIED", census=census, changed_event_ids=changed,
                swapped_event_ids=swapped,
                finals_not_in_slate=len(extra))


def torvik_aggregate(rows_path, note):
    import statistics as st
    b = Path(rows_path).read_bytes(); j = json.loads(b); r = j["rows"]
    if not r:
        raise SystemExit("NO_GRADED_ROWS")
    brier = lambda k: round(st.mean((x[k] - x["y"]) ** 2 for x in r), 5)
    return dict(status=j["status"], note=note, slate_date_ct=j["slate_date_ct"], receipt_sha256=j["receipt"]["sha256"],
                morning_sha256=j["morning_sha256"], espn_sha256=j["espn_sha256"], rows_file_sha256=sha(b),
                n_graded=j["n_graded"], excluded=j["excluded"], over_rate=round(st.mean(x["y"] for x in r), 4),
                mean_p={k: round(st.mean(x[k] for x in r), 4) for k in ("p_A", "p_B", "p_M")},
                brier={"arm_A": brier("p_A"), "arm_B": brier("p_B"), "market_M": brier("p_M")})


def main(argv=None, gh=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("manifest")
    for k in ("--date", "--csv", "--slate", "--receipt", "--out"):
        m.add_argument(k, required=True)
    v = sub.add_parser("verify-snapshot")
    for k in ("--date", "--csv", "--slate", "--receipt", "--repo-dir", "--commit", "--receipt-path", "--repo",
              "--branch"):
        v.add_argument(k, required=True)
    v.add_argument("--manifest-path")
    o = sub.add_parser("reorient-finals")
    for k in ("--slate", "--final", "--out"):
        o.add_argument(k, required=True)
    g = sub.add_parser("torvik-aggregate")
    g.add_argument("--rows", required=True); g.add_argument("--out", required=True)
    g.add_argument("--note", default="Aggregate only; per-row file (contains DK prices) kept in the owner's private "
                                      "Drive, sha256 below. Descriptive per date; inference only via forward.py summary.")
    x = sub.add_parser("verify-fixtures")
    x.add_argument("--slate", required=True); x.add_argument("--final", required=True)
    a = ap.parse_args(argv)
    if a.cmd == "manifest":
        out = manifest(a.date, a.csv, a.slate, a.receipt)
        Path(a.out).write_text(json.dumps(out, indent=1) + "\n")
    elif a.cmd == "verify-snapshot":
        out = verify_snapshot(a, gh)
    elif a.cmd == "reorient-finals":
        doc, out = reorient_finals(a.slate, a.final)
        Path(a.out).write_text(json.dumps(doc))
    elif a.cmd == "torvik-aggregate":
        out = torvik_aggregate(a.rows, a.note)
        Path(a.out).write_text(json.dumps(out, indent=1) + "\n")
    else:
        out = verify_fixtures(a.slate, a.final)
    print(json.dumps(out, indent=1))
    return 1 if out.get("status") == "FAIL" else 0


if __name__ == "__main__":
    sys.exit(main())
