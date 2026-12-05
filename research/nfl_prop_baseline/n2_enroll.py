"""N2 forward-enrollment gate (PREREG_n2_forward.md; owner audit #57 c7447142604). PAPER / 0u / NON_COUNTED.

Non-model wrapper: N2's code, parameters and pricer are untouched (n2_depth.py at freeze d9bb4127). n2_depth.price()
alone is DIAGNOSTIC ONLY: its `kickoff_after_capture` field is a hard-coded label, not a check. Only rows that pass
this gate are enrolled, and the gate's verified timestamps replace that label.

A row is ENROLLED only if every check passes; otherwise it is kept, with every failing reason, as NOT_ENROLLED:
  * capture file bytes match the receipt's SHA256; receipt book == DraftKings, source == dk_rendered_page;
  * any per-row book column says DraftKings; market is one of N2's four; both prices are valid American odds;
  * timestamps are timezone-explicit and ordered: FREEZE_UTC < capture_utc <= file_receipt_utc <
    prediction_utc < kickoff_utc (kickoff = nflverse schedule gameday + gametime, US-Eastern; equal = reject);
  * exactly one scheduled game; no conflicting duplicate row identity (game, player, market, line) in the capture.
Source authentication: the DK page bytes are not archived, so the book is DECLARED by the capture process, not
verified. Every enrolled row carries source_authentication = UNVERIFIED_DECLARED_DK_RENDERED.
The file receipt time should be an independent server timestamp (Google Drive createdTime of the uploaded capture).
The public record (no prices) is committed before kickoff; the git push is the prediction receipt.

  enroll --capture CSV --receipt RECEIPT.json (+ n2_depth price args) --out-dir DIR
"""
import argparse, collections, csv, datetime as dt, hashlib, json, sys, tempfile
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import n2_depth as N2  # noqa: E402  (frozen model, imported unchanged)
import p1_reconstructed as R  # noqa: E402

FREEZE_UTC = dt.datetime(2026, 12, 5, 22, 50, 18, tzinfo=dt.timezone.utc)   # commit d9bb4127
CT, ET = ZoneInfo("America/Chicago"), ZoneInfo("America/New_York")
BOOK_COLS = ("book", "bookmaker", "sportsbook")


def sha256(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def aware(s):
    """ISO timestamp -> UTC; raises on a naive timestamp."""
    t = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
    if t.tzinfo is None:
        raise ValueError("NAIVE_TIMESTAMP")
    return t.astimezone(dt.timezone.utc)


def odds_ok(v):
    try:
        x = float(v)
    except (TypeError, ValueError):
        return False
    return x == int(x) and abs(x) >= 100


def capture_utc(row, capture_date):
    if row.get("capture_utc"):
        return aware(row["capture_utc"])
    hh, mm = row["capture_time_ct"].split()[0].split(":"); ap = row["capture_time_ct"].split()[1].upper()
    if ap not in ("AM", "PM"):
        raise ValueError("BAD_CAPTURE_TIME")
    return dt.datetime(capture_date.year, capture_date.month, capture_date.day, int(hh) % 12 + 12 * (ap == "PM"),
                       int(mm), tzinfo=CT).astimezone(dt.timezone.utc)


def kickoffs(games_csv, season):
    out = collections.defaultdict(list)
    for r in csv.DictReader(open(games_csv)):
        if int(r["season"]) == season and r["game_type"] == "REG":
            k = dt.datetime.fromisoformat(f"{r['gameday']}T{r['gametime']}").replace(tzinfo=ET).astimezone(
                dt.timezone.utc) if r["gametime"] else None
            out[(r["away_team"], r["home_team"])].append((r["game_id"], dt.date.fromisoformat(r["gameday"]), k))
    return out


def gate_rows(rows, receipt, ko, prediction_utc):
    """Pure gate: returns [(row, capture_utc, kickoff_utc, game_id, [reasons])]."""
    cd = dt.date.fromisoformat(receipt["capture_date"])
    file_utc = aware(receipt["file_receipt_utc"])
    seen = collections.defaultdict(set)
    out = []
    for r in rows:
        why = []
        b = next((r[c] for c in BOOK_COLS if r.get(c, "").strip()), None)
        if b is not None and b.strip().lower() != "draftkings":
            why.append("NOT_DRAFTKINGS")
        if r["market"] not in N2.MARKET:
            why.append("MARKET_NOT_IN_N2")
        if not (odds_ok(r.get("over_price")) and odds_ok(r.get("under_price"))):
            why.append("INVALID_OR_ONE_SIDED_ODDS")
        try:
            cu = capture_utc(r, cd)
        except (ValueError, KeyError, IndexError):
            cu = None; why.append("BAD_OR_NAIVE_CAPTURE_TIME")
        try:
            aw, hm = (R.team_abbr(t) for t in r["game"].split(" @ "))
        except ValueError:
            aw = hm = None
        g = [x for x in ko.get((aw, hm), []) if 0 <= (x[1] - cd).days <= 4]
        gid = kick = None
        if len(g) != 1:
            why.append("NO_UNIQUE_SCHEDULED_GAME")
        else:
            gid, _, kick = g[0]
            if kick is None:
                why.append("NO_KICKOFF_TIME")
        if cu is not None:
            if not cu > FREEZE_UTC:
                why.append("CAPTURE_NOT_AFTER_FREEZE")
            if not cu <= file_utc:
                why.append("CAPTURE_AFTER_FILE_RECEIPT")
            if kick is not None and not cu < kick:
                why.append("CAPTURE_NOT_BEFORE_KICKOFF")
        if not file_utc < prediction_utc:
            why.append("FILE_RECEIPT_NOT_BEFORE_PREDICTION")
        if kick is not None and not prediction_utc < kick:
            why.append("PREDICTION_NOT_BEFORE_KICKOFF")
        ident = (gid, r.get("player", "").strip().lower(), r["market"], r.get("line"))
        seen[ident].add((r.get("over_price"), r.get("under_price")))
        out.append([r, cu, kick, gid, why, ident])
    for x in out:
        if len(seen[x[5]]) > 1:
            x[4].append("CONFLICTING_DUPLICATE_IDENTITY")
    dup = collections.Counter(x[5] for x in out if not x[4])
    kept = set()
    for x in out:
        if not x[4] and dup[x[5]] > 1:
            if x[5] in kept:
                x[4].append("EXACT_DUPLICATE_COPY")
            kept.add(x[5])
    return [x[:5] for x in out]


def enroll(a):
    receipt = json.loads(Path(a.receipt).read_text())
    prediction_utc = dt.datetime.now(dt.timezone.utc)
    fatal = []
    if sha256(a.capture) != receipt.get("capture_file_sha256"):
        fatal.append("CAPTURE_SHA256_MISMATCH")
    if receipt.get("book") != "DraftKings" or receipt.get("source") != "dk_rendered_page":
        fatal.append("RECEIPT_NOT_DK_RENDERED")
    rows = list(csv.DictReader(open(a.capture, encoding="utf-8-sig")))
    rows = [r for r in rows if r.get("player", "").strip()]
    season = int(receipt["capture_date"][:4]) - (int(receipt["capture_date"][5:7]) < 3)
    gated = gate_rows(rows, receipt, kickoffs(a.games, season), prediction_utc)
    ok = [g for g in gated if not g[4] and not fatal]
    # price the passing rows with the frozen N2 code, unchanged
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td) / "pass.csv"
        with open(tmp, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0].keys()) if rows else ["player"]); w.writeheader()
            for g in ok:
                w.writerow(g[0])
        a.capture_date = receipt["capture_date"]; a.out = str(Path(td) / "priced.json"); real_capture = a.capture
        a.capture = str(tmp)
        N2.price(a)
        priced = json.loads(Path(a.out).read_text())
        a.capture = real_capture
    pk = {(p["game"], p["player"], p["market"], p["line"]): p for p in priced["rows"]}
    depth_audit = depth_flags(a.depth, inj_dups(a.inj_dir, season))
    recs, census = [], collections.Counter(fatal)
    for r, cu, kick, gid, why in gated:
        why = list(fatal) + why
        p = pk.get((r["game"], r["player"], r["market"], r["line"])) if not why else None
        if not why and p is None:
            why.append("N2_DID_NOT_PRICE")
        status = "ENROLLED" if not why else "NOT_ENROLLED"
        census[status] += 1
        for w in why:
            census[w] += 1
        rec = dict(status=status, reasons=why, game=r["game"], game_id=gid, player=r["player"], team=r.get("team"),
                   market=r["market"], line=r.get("line"), over_price=r.get("over_price"), under_price=r.get("under_price"),
                   capture_utc=cu.isoformat() if cu else None, kickoff_utc=kick.isoformat() if kick else None,
                   source_authentication="UNVERIFIED_DECLARED_DK_RENDERED")
        if p:
            rec.update(gsis_id=p["gsis_id"], p_market=p["p_market"], p_b=p["p_b"], p_n2=p["p_n2"], depth_rank=p["depth_rank"],
                       injury_report=p["injury_report"], audit_flags=depth_audit(p["gsis_id"], R.team_abbr(r["team"]), cu, p["week"]))
        recs.append(rec)
    inputs = {k: sha256(v) for k, v in dict(
        capture=a.capture, receipt=a.receipt, games=a.games, players=a.players, depth=a.depth, params=a.params,
        params_n1=a.params_n1, injuries=Path(a.inj_dir) / f"injuries_{season}.csv",
        stats=Path(a.stats_dir) / f"stats_player_week_{season}.csv", n2_depth=HERE / "n2_depth.py",
        n1_injury=HERE / "n1_injury.py", n2_enroll=Path(__file__)).items()}
    full = dict(status="RESEARCH_ONLY_PAPER_0U_NON_COUNTED", freeze_utc=FREEZE_UTC.isoformat(),
                prediction_utc=prediction_utc.isoformat(), receipt=receipt, input_sha256=inputs, census=dict(census), rows=recs)
    out = Path(a.out_dir); out.mkdir(parents=True, exist_ok=True)
    stem = f"n2_enroll_{receipt['capture_date']}_{inputs['capture'][:8]}"
    (out / f"{stem}_LOCAL_with_prices.json").write_text(json.dumps(full, indent=1) + "\n")
    local_sha = sha256(out / f"{stem}_LOCAL_with_prices.json")
    public = dict(full, local_record_sha256=local_sha,
                  rows=[{k: v for k, v in x.items() if k not in ("over_price", "under_price", "p_market")} for x in recs])
    public["receipt"] = {k: v for k, v in receipt.items()}
    (out / f"{stem}_public.json").write_text(json.dumps(public, indent=1) + "\n")
    print(json.dumps(dict(census=dict(census), public=str(out / f"{stem}_public.json"), local_sha256=local_sha), indent=1))


def inj_dups(inj_dir, season):
    """(week, team, gsis) keys whose final-report rows disagree (N1 resolves them by CSV order): audit only."""
    st = collections.defaultdict(set)
    p = Path(inj_dir) / f"injuries_{season}.csv"
    if p.exists():
        for r in csv.DictReader(open(p)):
            st[(int(r["week"]), r["team"], r["gsis_id"])].add(r.get("report_status") or "")
    return {k for k, v in st.items() if len(v) > 1}


def depth_flags(depth_csv, dups):
    """Audit only (N2's depth lookup is frozen): team/position multiplicity in the snapshot N2 used."""
    import bisect
    import pandas as pd
    d = pd.read_csv(depth_csv, usecols=["dt", "team", "gsis_id", "pos_grp", "pos_abb", "pos_rank"])
    d["t"] = pd.to_datetime(d.dt, utc=True); snaps = sorted(d.t.unique())

    def f(gsis, team, cu, week):
        flags = []
        i = bisect.bisect_left(snaps, pd.Timestamp(cu))
        if i:
            z = d[(d.t == snaps[i - 1]) & (d.gsis_id == gsis)]
            if z.team.nunique() > 1:
                flags.append("DEPTH_MULTI_TEAM")
            if len(z) and team not in set(z.team):
                flags.append("DEPTH_TEAM_DIFFERS_FROM_CAPTURE")
            o = z[(z.pos_grp == "3WR 1TE")]
            if o.pos_abb.nunique() > 1:
                flags.append("DEPTH_MULTI_OFFENSIVE_POSITION")
            if len(z) and not len(o):
                flags.append("DEPTH_NO_OFFENSIVE_ROW")
        if (week, team, gsis) in dups:
            flags.append("INJURY_DUPLICATE_CONFLICTING_STATUS")
        return flags
    return f


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    for k in ("--stats-dir", "--games", "--inj-dir", "--p1", "--pricer", "--depth", "--params-n1", "--params",
              "--capture", "--receipt", "--players", "--out-dir"):
        ap.add_argument(k, required=True)
    enroll(ap.parse_args(argv))


if __name__ == "__main__":
    main()
