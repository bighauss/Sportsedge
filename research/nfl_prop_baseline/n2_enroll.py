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

  manifest (+ n2_depth price args) --manifest results/n2_frozen_manifest.json
  enroll   --capture CSV --receipt RECEIPT.json --manifest M (+ price args) --out-dir DIR  -> PASSED_GATE_PENDING_RECEIPT
  (enroll optional: --wq-injuries P --wq-depth P --wq-manifest M  -> n2_wq_audit flags per priced row; audit only)
  verify   --public F --repo-path P --commit SHA --out V   -> ENROLLED only with a server push receipt before kickoff
"""
import argparse, collections, csv, datetime as dt, hashlib, json, math, subprocess, sys, tempfile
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
    return math.isfinite(x) and x == int(x) and abs(x) >= 100


def capture_utc(row, capture_date):
    """UTC from `capture_time_ct` (the field the frozen pricer reads); a `capture_utc` field must agree to the minute."""
    ct = ct_utc(row, capture_date)
    if row.get("capture_utc", "").strip():
        iso = aware(row["capture_utc"])
        if abs((iso - ct).total_seconds()) >= 60:
            raise ValueError("CONTRADICTORY_CAPTURE_TIMES")
    return ct


def ct_utc(row, capture_date):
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


def num_line(v):
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


def gate_rows(rows, receipt, ko, prediction_utc):
    """Pure gate: returns [(row, capture_utc, kickoff_utc, game_id, [reasons])]."""
    cd = dt.date.fromisoformat(receipt["capture_date"])
    file_utc = aware(receipt["file_receipt_utc"])
    seen = collections.defaultdict(set)
    out = []
    for r in rows:
        why = []
        books = {r[c].strip().lower() for c in BOOK_COLS if (r.get(c) or "").strip()}
        if books and books != {"draftkings"}:
            why.append("NOT_DRAFTKINGS_OR_CONFLICTING_BOOK_LABELS")
        if r["market"] not in N2.MARKET:
            why.append("MARKET_NOT_IN_N2")
        if not (odds_ok(r.get("over_price")) and odds_ok(r.get("under_price"))):
            why.append("INVALID_OR_ONE_SIDED_ODDS")
        line = num_line(r.get("line"))
        if line is None:
            why.append("INVALID_LINE")
        cu = None
        try:
            cu = capture_utc(r, cd)
        except ValueError as e:
            why.append("CONTRADICTORY_CAPTURE_TIMES" if str(e) == "CONTRADICTORY_CAPTURE_TIMES" else "BAD_OR_NAIVE_CAPTURE_TIME")
        except (KeyError, IndexError, AttributeError):
            why.append("BAD_OR_NAIVE_CAPTURE_TIME")
        try:
            aw, hm = (R.team_abbr(t) for t in r["game"].split(" @ "))
        except ValueError:
            aw = hm = None
        team = R.team_abbr(r["team"]) if (r.get("team") or "").strip() else None
        if team is None or team not in (aw, hm):
            why.append("PLAYER_TEAM_NOT_IN_GAME")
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
        # identity: one main line per (game, team, player, market); any second line or price set is a conflict
        ident = (gid, team, " ".join((r.get("player") or "").lower().split()), r["market"])
        seen[ident].add((line, num_line(r.get("over_price")), num_line(r.get("under_price"))))
        out.append([r, cu, kick, gid, why, ident])
    for x in out:
        if len(seen[x[5]]) > 1:
            x[4].append("CONFLICTING_DUPLICATE_IDENTITY")
    kept = set()
    for x in out:
        if not x[4]:
            if x[5] in kept:
                x[4].append("EXACT_DUPLICATE_COPY")
            kept.add(x[5])
    return [x[:5] for x in out]


FROZEN_CODE = ("n2_depth.py", "n1_injury.py", "p1_reconstructed.py", "p1r_b.py", "p1r_c.py", "baseline.py",
               "propline_holdout.py")
TRAIN_STATS = tuple(f"stats_player_week_{y}.csv" for y in range(2018, 2026))


def dependency_hashes(a):
    root = HERE.parents[1]
    d = {f"code/{c}": sha256(HERE / c) for c in FROZEN_CODE}
    d["engine/sportsedge_v5.py"] = sha256(root / "engine" / "sportsedge_v5.py")
    d["p1/props_model.py"] = sha256(a.p1); d["p1/empirical_ratio_pricer.py"] = sha256(a.pricer)
    d["params/n2"] = sha256(a.params); d["params/n1"] = sha256(a.params_n1)
    for f in TRAIN_STATS:
        d[f"train/{f}"] = sha256(Path(a.stats_dir) / f)
    return d


def manifest(a):
    Path(a.manifest).write_text(json.dumps(dict(freeze_commit="d9bb4127", freeze_utc=FREEZE_UTC.isoformat(),
                                                note="dependency fingerprints; enroll refuses on any mismatch",
                                                sha256=dependency_hashes(a)), indent=1) + "\n")
    print(Path(a.manifest).read_text())


def enroll(a):
    receipt = json.loads(Path(a.receipt).read_text())
    fatal = []
    frozen = json.loads(Path(a.manifest).read_text())["sha256"]; now_deps = dependency_hashes(a)
    drift = sorted(k for k in frozen if frozen[k] != now_deps.get(k))
    if drift:
        fatal.append("MODEL_FINGERPRINT_MISMATCH:" + ",".join(drift))
    if sha256(a.capture) != receipt.get("capture_file_sha256"):
        fatal.append("CAPTURE_SHA256_MISMATCH")
    if receipt.get("book") != "DraftKings" or receipt.get("source") != "dk_rendered_page":
        fatal.append("RECEIPT_NOT_DK_RENDERED")
    rows = list(csv.DictReader(open(a.capture, encoding="utf-8-sig")))
    rows = [r for r in rows if (r.get("player") or "").strip()]
    season = int(receipt["capture_date"][:4]) - (int(receipt["capture_date"][5:7]) < 3)
    ko = kickoffs(a.games, season)
    gated = gate_rows(rows, receipt, ko, dt.datetime.now(dt.timezone.utc))     # provisional time, re-checked below
    ok = [g for g in gated if not g[4] and not fatal]
    with tempfile.TemporaryDirectory() as td:                                  # frozen N2 code, unchanged
        tmp = Path(td) / "pass.csv"
        with open(tmp, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0].keys()) if rows else ["player"]); w.writeheader()
            for g in ok:
                w.writerow(g[0])
        b = argparse.Namespace(**vars(a)); b.capture = str(tmp); b.capture_date = receipt["capture_date"]
        b.out = str(Path(td) / "priced.json")
        N2.price(b)
        priced = json.loads(Path(b.out).read_text())
    pk = {(p["game"], p["player"], p["market"], p["line"]): p for p in priced["rows"]}
    depth_audit = depth_flags(a.depth, inj_dups(a.inj_dir, season))
    wq, wq_inputs = None, {}
    if a.wq_injuries:                                  # audit only: never alters reasons, status or prices
        try:                                           # any audit failure -> AUDIT_UNAVAILABLE, never fatal
            import n2_wq_audit as WQA
            wq_inputs = WQA.manifest_check(a.wq_manifest, season, {"injuries": a.wq_injuries, "depth_charts": a.wq_depth})
            bad = [k for k, v in wq_inputs.items() if isinstance(v, dict) and not v["match"]]
            if bad:
                raise ValueError("WQ_CHECKSUM_MISMATCH:" + ",".join(bad))
            wq = WQA.WQ(a.wq_injuries, a.wq_depth, a.players)
            nfl_inj = N2.N1.load_injuries(a.inj_dir, a.games, [season])[0]
        except Exception as err:                        # noqa: BLE001 - audit is optional by design
            wq, wq_inputs = None, dict(wq_inputs, audit_unavailable=f"{type(err).__name__}: {err}"[:300])
    recs = []
    for r, cu, kick, gid, why in gated:
        why = list(fatal) + why
        p = pk.get((r["game"], r["player"], r["market"], r["line"])) if not why else None
        if not why and p is None:
            why.append("N2_DID_NOT_PRICE")
        if p and aware(p["capture_utc"]) != cu:
            why.append("PRICER_CAPTURE_TIME_DIFFERS_FROM_GATE"); p = None
        rec = dict(reasons=why, game=r["game"], game_id=gid, player=r["player"], team=r.get("team"), market=r["market"],
                   line=r.get("line"), over_price=r.get("over_price"), under_price=r.get("under_price"),
                   capture_utc=cu.isoformat() if cu else None, kickoff_utc=kick.isoformat() if kick else None,
                   source_authentication="UNVERIFIED_DECLARED_DK_RENDERED")
        if p:
            rec.update(gsis_id=p["gsis_id"], p_market=p["p_market"], p_b=p["p_b"], p_n2=p["p_n2"], depth_rank=p["depth_rank"],
                       injury_report=p["injury_report"], audit_flags=depth_audit(p["gsis_id"], R.team_abbr(r["team"]), cu, p["week"]))
            if wq:
                try:
                    tst = nfl_inj.get((season, p["week"], R.team_abbr(r["team"])), {})
                    rec["wq_audit"] = wq.audit(p["gsis_id"], R.team_abbr(r["team"]), cu, tst.get(p["gsis_id"], ""),
                                               p["depth_rank"], tst)
                except Exception as err:                # noqa: BLE001
                    rec["wq_audit"] = dict(flags=["WQ_AUDIT_UNAVAILABLE"], error=f"{type(err).__name__}: {err}"[:200])
            elif a.wq_injuries:
                rec["wq_audit"] = dict(flags=["WQ_AUDIT_UNAVAILABLE"])
        recs.append(rec)
    # prediction time is taken AFTER pricing; a row still needs a verified pre-kickoff push receipt (verify) to enroll
    prediction_utc = dt.datetime.now(dt.timezone.utc)
    census = collections.Counter()
    for rec in recs:
        if rec["kickoff_utc"] and not prediction_utc < aware(rec["kickoff_utc"]) and "PREDICTION_NOT_BEFORE_KICKOFF" not in rec["reasons"]:
            rec["reasons"].append("PREDICTION_NOT_BEFORE_KICKOFF")
        rec["status"] = "PASSED_GATE_PENDING_RECEIPT" if not rec["reasons"] else "NOT_ENROLLED"
        census[rec["status"]] += 1
        for w in rec["reasons"]:
            census[w] += 1
    inputs = dict(now_deps, capture=sha256(a.capture), receipt=sha256(a.receipt), games=sha256(a.games),
                  players=sha256(a.players), depth=sha256(a.depth), n2_enroll=sha256(__file__),
                  injuries=sha256(Path(a.inj_dir) / f"injuries_{season}.csv"),
                  stats_current=sha256(Path(a.stats_dir) / f"stats_player_week_{season}.csv"))
    if a.wq_injuries:
        inputs.update(n2_wq_audit=sha256(HERE / "n2_wq_audit.py"), wq=wq_inputs)
    full = dict(status="RESEARCH_ONLY_PAPER_0U_NON_COUNTED", freeze_utc=FREEZE_UTC.isoformat(),
                prediction_utc=prediction_utc.isoformat(), receipt=receipt, input_sha256=inputs, census=dict(census),
                pricer_census=priced["census"], rows=recs)
    out = Path(a.out_dir); out.mkdir(parents=True, exist_ok=True)
    stem = f"n2_enroll_{receipt['capture_date']}_{inputs['capture'][:8]}"
    (out / f"{stem}_LOCAL_with_prices.json").write_text(json.dumps(full, indent=1) + "\n")
    local_sha = sha256(out / f"{stem}_LOCAL_with_prices.json")
    public = dict(full, local_record_sha256=local_sha,
                  rows=[{k: v for k, v in x.items() if k not in ("over_price", "under_price", "p_market")} for x in recs])
    (out / f"{stem}_public.json").write_text(json.dumps(public, indent=1) + "\n")
    print(json.dumps(dict(census=dict(census), public=str(out / f"{stem}_public.json"), local_sha256=local_sha), indent=1))


def verify(a):
    """ENROLLED iff the exact public record was pushed (GitHub server push time, repository activity API) strictly
    before the row's kickoff and its committed blob equals the local public file."""
    pub = json.loads(Path(a.public).read_text())
    blob = subprocess.run(["git", "hash-object", a.public], capture_output=True, text=True, check=True).stdout.strip()
    tree = subprocess.run(["git", "rev-parse", f"{a.commit}:{a.repo_path}"], capture_output=True, text=True, check=True).stdout.strip()
    acts = json.loads(subprocess.run(["gh", "api", f"repos/{a.repo}/activity?ref={a.branch}&per_page=100"],
                                     capture_output=True, text=True, check=True).stdout)
    pushes = [aware(x["timestamp"]) for x in acts if x.get("after") == a.commit or a.commit in (x.get("after") or "")]
    census = collections.Counter()
    bad = "PUBLIC_BLOB_MISMATCH" if blob != tree else None if pushes else "NO_SERVER_PUSH_RECEIPT"
    push_utc = min(pushes) if pushes else None
    for r in pub["rows"]:
        if r["status"] == "PASSED_GATE_PENDING_RECEIPT":
            if bad:
                r["status"] = "NOT_ENROLLED"; r["reasons"].append(bad)
            elif push_utc < aware(r["kickoff_utc"]):
                r["status"] = "ENROLLED"
            else:
                r["status"] = "NOT_ENROLLED"; r["reasons"].append("PUSH_NOT_BEFORE_KICKOFF")
        census[r["status"]] += 1
    out = dict(public_record=a.repo_path, commit=a.commit, push_utc=push_utc.isoformat() if push_utc else None,
               blob=blob, census=dict(census),
               enrolled=[dict(game_id=r["game_id"], player=r["player"], market=r["market"], line=r["line"])
                         for r in pub["rows"] if r["status"] == "ENROLLED"])
    Path(a.out).write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps({k: out[k] for k in ("push_utc", "census")}, indent=1))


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
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("manifest", "enroll"):
        s = sub.add_parser(name)
        for k in ("--stats-dir", "--games", "--inj-dir", "--p1", "--pricer", "--depth", "--params-n1", "--params",
                  "--manifest", "--players"):
            s.add_argument(k, required=True)
        if name == "enroll":
            for k in ("--capture", "--receipt", "--out-dir"):
                s.add_argument(k, required=True)
            for k in ("--wq-injuries", "--wq-depth", "--wq-manifest"):
                s.add_argument(k, default=None)
    v = sub.add_parser("verify")
    for k in ("--public", "--repo-path", "--commit", "--out"):
        v.add_argument(k, required=True)
    v.add_argument("--repo", default="bighauss/Sportsedge"); v.add_argument("--branch", default="claude/nfl-prop-market-baseline-20261205")
    a = ap.parse_args(argv)
    {"manifest": manifest, "enroll": enroll, "verify": verify}[a.cmd](a)


if __name__ == "__main__":
    main()
