"""Capture integrity checker for DK rendered-page capture CSVs in Drive (owner priority, #57 2026-12-06). PAPER / 0u.

Runs right after a capture window, before enrollment/scoring uses the file. It reads the downloaded CSV plus the
Drive metadata of every file matching the window's name prefix, and reports a verdict with counts only (no prices):
  FAIL      the file cannot serve as evidence: missing; created outside the window; overwritten (modifiedTime !=
            createdTime); bytes differ from Drive (md5/size); empty or missing columns; a row captured after the
            file's Drive receipt; a row whose capture time is outside the declared window, or whose capture_utc
            contradicts capture_time_ct; an expected game with no ELIGIBLE row (needs --games, --expect-kickoff).
  Every row that is malformed, out of window, after the receipt, invalid-priced, off-schedule, at/after kickoff
  or part of a conflicting duplicate is QUARANTINED (info.rows_quarantined_by_reason); coverage counts only the
  remaining eligible rows (info.games_eligible), never the raw rows (info.games).
            The Drive connector exposes no md5, so "these bytes are the original upload" is shown by: the file was
            downloaded by --drive-id, its fileSize equals the local byte count, it has exactly one revision, and
            modifiedTime == createdTime, all read at download time.
  DEGRADED  usable but flagged: several files in the window; malformed rows; unparseable capture time; invalid
            prices (one-sided rows are counted in info, not flagged); conflicting duplicate rows; rows for games already kicked off; games outside the
            expected waves; capture span > 30 min.
  OK        none of the above.
It never edits, renames or deletes a capture and never fills a gap.

  python3 -I capture_check.py --meta DRIVE_META.json --window-start ISO --window-end ISO --capture-date YYYY-MM-DD \
      [--file CAPTURE.csv --drive-id ID] [--games nflverse_games.csv --expect-kickoff ISO ...] --out RESULT.json
  DRIVE_META.json: list of {id, name, createdTime, modifiedTime, fileSize, revisions} for the window's name prefix
  (revisions = number of entries from the Drive revisions list; -1 if it could not be read).
  --sha-verify POINTER.json (sha_receipt.py): re-verified from the committed receipt bytes and the GitHub server's
  push activity (never trusted as written); the file's SHA-256 must have been pushed strictly before the first
  expected kickoff (else the window end); otherwise DEGRADED NO_SHA_RECEIPT_BEFORE_START, METADATA_ONLY_UNVERIFIED.
  `verdict` is source integrity only; `evidence_status` is EVIDENCE_GRADE only with a non-FAIL verdict AND a
  hash verified before start. Consumers must not promote verdict OK alone.
  Exit status: 0 OK, 1 DEGRADED, 2 FAIL.
"""
import argparse, collections, csv, datetime as dt, hashlib, json, math, re, sys
from pathlib import Path as _P
sys.path.insert(0, str(_P(__file__).resolve().parent))
from pathlib import Path
from zoneinfo import ZoneInfo

CT, ET = ZoneInfo("America/Chicago"), ZoneInfo("America/New_York")
COLS = ("player", "team", "game", "market", "line", "over_price", "under_price", "capture_time_ct")
SPAN_MIN = 30
# DK labels: "ATL Falcons @ MIN Vikings"; the New York / Los Angeles pairs need the full label (as p1_reconstructed).
ABBR = {"LAR": "LA", "WSH": "WAS", "JAC": "JAX"}
LABEL = {"NY Jets": "NYJ", "NY Giants": "NYG", "LA Chargers": "LAC", "LA Rams": "LA"}


def aware(s):
    t = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
    if t.tzinfo is None:
        raise ValueError(f"timezone-naive time {s!r}")
    return t.astimezone(dt.timezone.utc)


def team(label):
    label = label.strip()
    return LABEL.get(label, ABBR.get(label.split()[0], label.split()[0])) if label else ""


def ct_time(v, day):
    """'08:28 AM' / '8:28 PM' / '09:08 CT' (24 h) / '2026-11-30 09:14 CT' -> UTC, else None."""
    m = re.fullmatch(r"\s*(?:(\d{4}-\d{2}-\d{2})\s+)?(\d{1,2}):(\d{2})\s*(AM|PM|CT)?\s*", v or "", re.I)
    if not m:
        return None
    d = dt.date.fromisoformat(m[1]) if m[1] else day
    h, mi, suf = int(m[2]), int(m[3]), (m[4] or "").upper()
    if suf in ("AM", "PM"):
        if not 1 <= h <= 12:
            return None
        h = h % 12 + 12 * (suf == "PM")
    if h > 23 or mi > 59:
        return None
    return dt.datetime(d.year, d.month, d.day, h, mi, tzinfo=CT).astimezone(dt.timezone.utc)


def price_ok(v):
    try:
        x = float(v)
    except (TypeError, ValueError):
        return False
    return math.isfinite(x) and x == int(x) and abs(x) >= 100


def kickoffs(games_csv, day):
    out = {}
    for r in csv.DictReader(open(games_csv)):
        if r["gameday"] in (day.isoformat(), (day + dt.timedelta(days=1)).isoformat()) and r["gametime"]:
            out[(r["away_team"], r["home_team"])] = dt.datetime.fromisoformat(
                f"{r['gameday']}T{r['gametime']}").replace(tzinfo=ET).astimezone(dt.timezone.utc)
    return out


def check(a):
    fail, deg, info = collections.Counter(), collections.Counter(), {}
    ws, we, day = aware(a.window_start), aware(a.window_end), dt.date.fromisoformat(a.capture_date)
    metas = json.loads(Path(a.meta).read_text())
    inwin = [m for m in metas if ws <= aware(m["createdTime"]) <= we]
    info["drive_files_matching_prefix"], info["drive_files_in_window"] = len(metas), len(inwin)
    if len(metas) > len(inwin):
        info["files_outside_window"] = [m["name"] for m in metas if m not in inwin]
    if not inwin:
        fail["NO_FILE_CREATED_IN_WINDOW"] += 1
    if len(inwin) > 1:
        deg["MULTIPLE_FILES_IN_WINDOW"] += 1
    meta = None
    if a.file:
        b = Path(a.file).read_bytes()
        md5, sha = hashlib.md5(b).hexdigest(), hashlib.sha256(b).hexdigest()
        info.update(file_sha256=sha, file_md5=md5, file_bytes=len(b))
        meta = next((m for m in metas if m["id"] == a.drive_id), None)
        if meta is None:
            fail["DOWNLOADED_FILE_NOT_IN_DRIVE_LISTING"] += 1
        else:
            info.update(drive_id=meta["id"], drive_name=meta["name"], drive_createdTime=meta["createdTime"],
                        drive_modifiedTime=meta["modifiedTime"])
            if meta not in inwin:
                fail["FILE_CREATED_OUTSIDE_WINDOW"] += 1
            if str(meta.get("fileSize")) != str(len(b)):
                fail["SIZE_MISMATCH"] += 1
            if meta.get("revisions") != 1:
                fail["NOT_SINGLE_REVISION"] += 1
    elif inwin:
        fail["FILE_NOT_DOWNLOADED"] += 1
    for m in inwin:
        if aware(m["modifiedTime"]) != aware(m["createdTime"]):
            fail["OVERWRITTEN_AFTER_CREATION"] += 1
    if a.file:
        rows = list(csv.DictReader(open(a.file, newline="", encoding="utf-8")))
        info["rows"] = len(rows)
        miss = [c for c in COLS if c not in (rows[0].keys() if rows else ())]
        if not rows:
            fail["EMPTY_FILE"] += 1
        elif miss:
            fail["MISSING_COLUMNS"] += 1; info["missing_columns"] = miss
        else:
            receipt = aware(meta["createdTime"]) if meta else None
            ko = kickoffs(a.games, day) if a.games else {}
            caps, seen, games, one_sided = [], collections.defaultdict(set), collections.Counter(), 0
            quar, cand = collections.Counter(), []
            for r in rows:
                if " @ " not in (r["game"] or "") or not (r["market"] or "").strip():
                    deg["MALFORMED_ROW"] += 1; quar["MALFORMED_ROW"] += 1; continue
                t = ct_time(r["capture_time_ct"], day)
                if t is None:
                    deg["UNPARSEABLE_CAPTURE_TIME"] += 1; quar["UNPARSEABLE_CAPTURE_TIME"] += 1; continue
                why = []
                if (r.get("capture_utc") or "").strip():
                    try:
                        if abs((aware(r["capture_utc"]) - t).total_seconds()) >= 60:
                            why.append("CONTRADICTORY_CAPTURE_TIMES")
                    except ValueError:
                        why.append("CONTRADICTORY_CAPTURE_TIMES")
                caps.append(t)
                if not ws <= t <= we:
                    why.append("ROW_OUTSIDE_CAPTURE_WINDOW")
                if receipt and t > receipt:
                    why.append("ROW_CAPTURED_AFTER_DRIVE_RECEIPT")
                for w in why:
                    fail[w] += 1
                if not price_ok(r["over_price"]) or ((r["under_price"] or "").strip() and not price_ok(r["under_price"])):
                    deg["INVALID_PRICE"] += 1; why.append("INVALID_PRICE")
                elif not (r["under_price"] or "").strip():
                    one_sided += 1                     # DK shows some props one-sided: counted, not a defect
                seen[(r["game"], r["player"], r["market"], r["line"])].add((r["over_price"], r["under_price"]))
                aw, hm = (team(x) for x in r["game"].split(" @ "))
                games[(aw, hm)] += 1
                k = ko.get((aw, hm))
                if ko and k is None:
                    deg["ROW_GAME_NOT_ON_SCHEDULE"] += 1; why.append("ROW_GAME_NOT_ON_SCHEDULE")
                elif k is not None and t >= k:
                    deg["ROW_CAPTURED_AT_OR_AFTER_KICKOFF"] += 1; why.append("ROW_CAPTURED_AT_OR_AFTER_KICKOFF")
                cand.append(((r["game"], r["player"], r["market"], r["line"]), (aw, hm), why))
            eligible = collections.Counter()
            for key, g, why in cand:                 # conflicting duplicates are quarantined as a whole identity
                if len(seen[key]) > 1:
                    why = why + ["CONFLICTING_DUPLICATE_ROWS"]
                for w in why:
                    quar[w] += 1
                if not why:
                    eligible[g] += 1
            info["rows_eligible"] = sum(eligible.values())
            info["rows_quarantined_by_reason"] = dict(quar)
            info["games_eligible"] = {f"{x}@{y}": n for (x, y), n in sorted(eligible.items())}
            deg["CONFLICTING_DUPLICATE_ROWS"] += sum(len(v) > 1 for v in seen.values())
            if caps:
                info.update(capture_first_utc=min(caps).isoformat(), capture_last_utc=max(caps).isoformat())
                if (max(caps) - min(caps)).total_seconds() > SPAN_MIN * 60:
                    deg["CAPTURE_SPAN_OVER_30_MIN"] += 1
            info["one_sided_rows"] = one_sided
            info["games"] = {f"{x}@{y}": n for (x, y), n in sorted(games.items())}
            if a.expect_kickoff:
                want = {aware(x) for x in a.expect_kickoff}
                exp = {g for g, k in ko.items() if k in want}
                info["expected_games"] = sorted(f"{x}@{y}" for x, y in exp)
                missing = sorted(f"{x}@{y}" for x, y in exp - set(eligible))   # coverage = ELIGIBLE rows only
                if missing:
                    fail["EXPECTED_GAME_MISSING"] += len(missing); info["expected_games_missing"] = missing
                extra = sorted(f"{x}@{y}" for x, y in set(games) - exp)
                if extra:
                    deg["GAME_OUTSIDE_EXPECTED_WAVES"] += len(extra); info["games_outside_expected_waves"] = extra
    if a.file and (a.sha_verify or a.comment_receipt):
        import comment_receipt, sha_receipt
        want = [aware(x) for x in a.expect_kickoff] or [we]
        anchor = min(want)
        p, reasons, src = None, [], None
        if a.sha_verify:
            p, r = sha_receipt.verified_before(a.sha_verify, info["file_sha256"], anchor, a.receipt_repo)
            reasons += r; src = "GIT_PUSH" if p else None
        if a.comment_receipt:
            q, r = comment_receipt.verified_before(a.comment_receipt, info["file_sha256"], Path(a.file).stat().st_size,
                                                   a.drive_id, anchor, a.comment_author, a.comment_app)
            reasons += r
            if q and (p is None or q < p):
                p, src = q, "ISSUE_COMMENT"
        info["sha_receipt"] = dict(anchor_before=anchor.isoformat(), push_utc=p.isoformat() if p else None,
                                   source=src, status="SHA_VERIFIED_BEFORE_START" if p else "METADATA_ONLY_UNVERIFIED",
                                   reasons=sorted(set(reasons)))
        if p is None:
            deg["NO_SHA_RECEIPT_BEFORE_START"] += 1
    elif a.file:
        info["sha_receipt"] = dict(status="METADATA_ONLY_UNVERIFIED", note="no --sha-verify or --comment-receipt given")
    fail, deg = +fail, +deg
    verdict = "FAIL" if fail else "DEGRADED" if deg else "OK"
    # source integrity (verdict) and hash-before-start are separate; only both together are evidence-grade
    hashed = info.get("sha_receipt", {}).get("status") == "SHA_VERIFIED_BEFORE_START"
    evidence = "EVIDENCE_GRADE" if verdict != "FAIL" and hashed else "NOT_EVIDENCE_GRADE"
    return dict(status="RESEARCH_ONLY_PAPER_0U", verdict=verdict, evidence_status=evidence,
                fail=dict(fail), degraded=dict(deg),
                window=[ws.isoformat(), we.isoformat()], info=info)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--meta", required=True); ap.add_argument("--file"); ap.add_argument("--drive-id")
    ap.add_argument("--window-start", required=True); ap.add_argument("--window-end", required=True)
    ap.add_argument("--capture-date", required=True); ap.add_argument("--games")
    ap.add_argument("--expect-kickoff", action="append", default=[]); ap.add_argument("--out", required=True)
    ap.add_argument("--sha-verify", action="append", default=[], help="sha_receipt.py POINTER file(s); re-verified")
    ap.add_argument("--receipt-repo", default=str(_P(__file__).resolve().parents[2]),
                    help="git checkout holding the receipts commits (default: this repository)")
    ap.add_argument("--comment-receipt", action="append", default=[],
                    help="OWNER/REPO#ISSUE:COMMENT_ID of a capture job's hash post; re-checked via the GitHub API")
    ap.add_argument("--comment-author", action="append", default=[], help="allowed comment author login(s); required")
    ap.add_argument("--comment-app", help="required GitHub App slug of the comment, if given")
    a = ap.parse_args(argv)
    if a.file and not a.drive_id:
        ap.error("--file needs --drive-id")
    if a.expect_kickoff and not a.games:
        ap.error("--expect-kickoff needs --games")
    res = check(a)
    Path(a.out).write_text(json.dumps(res, indent=1) + "\n")
    print(json.dumps({k: res[k] for k in ("verdict", "evidence_status", "fail", "degraded")}, indent=1))
    return {"OK": 0, "DEGRADED": 1, "FAIL": 2}[res["verdict"]]


if __name__ == "__main__":
    sys.exit(main())
