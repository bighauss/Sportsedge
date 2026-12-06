"""C1: market-relative calibration challenger for card probabilities (PREREG_c1_calibration.md). PAPER / 0u.

C1(p) = market_p + w * (model_p - market_p), one global w, fitted ONCE on chronological historical card slates
(graded pool, slate dates <= 2026-12-03) by log loss on a 0.00..1.00 grid (step 0.01), then frozen.
Paired controls on every scored row: MARKET (w = 0, the card's no-vig market_p) and FROZEN model (w = 1).
The frozen engine and its cards are untouched; C1 is computed beside them.

Forward scoring uses only slates dated after the freeze, and only rows whose game tipped strictly after the
card's independent receipt time (Drive createdTime). All priced rows are kept (fixed universe); the 1H and
long-shot subsets are predefined DIAGNOSTICS, never live suppression.

  fit   --pool graded_pool.csv --through 2026-12-03 --out c1_params.json
  score --params c1_params.json --slate ROWS.json:RECEIPT.json [...] --out c1_forward.json
        (ROWS.json from grade_cards.py --rows-out; RECEIPT.json binds the card bytes to a Drive time, see receipt_time)

Amendment A1 (owner exact-code review #57 c7447929433): with frozen w = 0, C1 equals the market on every row, so its
superiority gate is impossible. C1 is RETIRED_AS_EDGE_CHALLENGER and kept only as a MARKET_ONLY_CONTROL; the daily
scoring is the frozen card model vs the card's no-vig market plus the fixed 1H / long-shot diagnostics. Repairs: a
rows file supplied twice counts once; identity = (sport, ESPN event id, bet_type, pick); identical repeats in a card
are dropped, conflicting ones rejected; across card revisions the earliest receipted card wins; receipt must bind
the card bytes to an unrevised Drive upload (A1.1: size + single revision + modified == created); params hash pinned; probabilities/outcomes validated; slates after the stop date
refused; the grader's push/unmatched/non-priced census is reported.
Amendment A2 (owner review #57 c7448391705): Drive metadata is not cryptographic proof. A row is SHA_VERIFIED only if
its card's SHA-256 was pushed to GitHub before the row's tip, re-verified from authority (A2.1: --sha-verify
POINTER + --receipt-tool + --receipt-repo; a verify JSON is never trusted as written); the primary block
uses verified rows only. Metadata-only rows are reported separately as METADATA_ONLY_UNVERIFIED.
"""
import argparse, collections, csv, datetime as dt, hashlib, json, math, random
from pathlib import Path

SEED, REPS = 20261206, 2000
FREEZE_DATE = "2026-12-05"           # forward slates must be dated strictly after this
STOP_ROWS, STOP_GAMES, STOP_DATE = 600, 60, "2027-01-31"
ALPHA = 0.05 / 2                     # k = 2 as preregistered (A1: frozen model - market log loss and Brier)
LONGSHOT = 400                       # American price >= +400
ALPHA_A3 = 0.05 / 2                  # A3: k = 2 (EV_DOUBT model-minus-market log loss; EV_DOUBT won-minus-model)
A3_STOP_ROWS, A3_STOP_GAMES = 300, 40
A3_REGISTERED_UTC = "2026-12-06T01:20:45Z"   # GitHub server push of 22082719 (A3 text); earlier card receipts not enrolled
A3_DEADLINE_UTC = "2027-02-01T06:00:00Z"     # end of 2027-01-31 America/Chicago (CST, UTC-6)
PARAMS_SHA256 = "cdd9803a2797506715d05443d51d98a0c6fa920e5bf65ab7b393d90d15b01cd0"   # c1_params.json @ 72c30f33


def sha256(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def ll(p, y):
    p = min(max(p, 1e-6), 1 - 1e-6)
    return -math.log(p if y else 1 - p)


def c1(w, model, market):
    return market + w * (model - market)


def fit_w(rows):
    best = None
    for i in range(101):
        w = i / 100
        v = sum(ll(c1(w, r["model_p"], r["market_p"]), r["y"]) for r in rows) / len(rows)
        if best is None or v < best[1] - 1e-12:
            best = (w, v)
    return best


def pool_rows(path, through):
    out = []
    for r in csv.DictReader(open(path)):
        if r["market_p"] and r["outcome"] in ("WIN", "LOSS") and r["date"] <= through:
            out.append(dict(date=r["date"], game=f'{r["date"]}|{r["game"]}', family=r["family_group"],
                            model_p=float(r["model_p"]), market_p=float(r["market_p"]), y=float(r["outcome"] == "WIN")))
    return out


def fit(a):
    rows = pool_rows(a.pool, a.through)
    w, v = fit_w(rows)
    dates = sorted({r["date"] for r in rows})
    rolling = []                                             # chronological development check (historical, exposed)
    for i in range(1, len(dates)):
        tr = [r for r in rows if r["date"] < dates[i]]; te = [r for r in rows if r["date"] == dates[i]]
        wi = fit_w(tr)[0]
        rolling.append(dict(test_date=dates[i], train_rows=len(tr), test_rows=len(te), w=wi,
                            ll_c1=round(sum(ll(c1(wi, r["model_p"], r["market_p"]), r["y"]) for r in te) / len(te), 5),
                            ll_market=round(sum(ll(r["market_p"], r["y"]) for r in te) / len(te), 5),
                            ll_model=round(sum(ll(r["model_p"], r["y"]) for r in te) / len(te), 5)))
    out = dict(challenger="C1_MARKET_RELATIVE_SHRINK", w=w, train_logloss=round(v, 5),
               train=dict(pool_sha256=sha256(a.pool), through=a.through, rows=len(rows),
                          games=len({r["game"] for r in rows}), dates=dates),
               rolling_origin_development=rolling,
               note="w = 0 means C1 equals the no-vig market on the card; that is a legitimate frozen result.")
    Path(a.out).write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps(out, indent=1))


def boot(rows, f):
    by = collections.defaultdict(list)
    for r in rows:
        by[r["game"]].append(r)
    keys = sorted(by)
    if len(keys) < 5:
        return dict(ci=None, games=len(keys), status="WITHHELD_UNDER_5_GAMES")
    rng, st = random.Random(SEED), []
    for _ in range(REPS):
        st.append(f([x for k in (rng.choice(keys) for _ in keys) for x in by[k]]))
    st.sort()
    lo, hi = int(REPS * ALPHA / 2), int(REPS * (1 - ALPHA / 2)) - 1
    return dict(ci=[round(st[lo], 5), round(st[hi], 5)], games=len(keys), level=1 - ALPHA,
                status="CONFIRMATORY_SIZE" if len(keys) >= 30 else "EXPLORATORY_UNDER_30_GAMES")


def mean(rows, k):
    return sum(r[k] for r in rows) / len(rows)


def block(rows, total):
    if not rows:
        return dict(n=0)
    for r in rows:
        r["ll_c1"], r["ll_mk"], r["ll_md"] = ll(r["p_c1"], r["y"]), ll(r["market_p"], r["y"]), ll(r["model_p"], r["y"])
        r["br_c1"], r["br_mk"], r["br_md"] = ((r[k] - r["y"]) ** 2 for k in ("p_c1", "market_p", "model_p"))
    return dict(n=len(rows), games=len({r["game"] for r in rows}), coverage=round(len(rows) / total, 4),
                logloss=dict(market=round(mean(rows, "ll_mk"), 5), model=round(mean(rows, "ll_md"), 5)),
                brier=dict(market=round(mean(rows, "br_mk"), 5), model=round(mean(rows, "br_md"), 5)),
                model_minus_market_ll=boot(rows, lambda z: mean(z, "ll_md") - mean(z, "ll_mk")),
                model_minus_market_brier=boot(rows, lambda z: mean(z, "br_md") - mean(z, "br_mk")))


def ev_doubt_test(rows, as_of):
    """Amendments A3 + A3.1 (audit #57 c7449148301). Fixed EV-doubt diagnostic, NOT adopted. Decision rows: SHA-verified,
    EV_DOUBT, card receipted at/after A3 registration (no retroactive enrollment). Both hypotheses use boot_a3."""
    import ev_doubt as D
    st, ss = D.stacks(rows), D.side_stacks(rows)
    for i, r in enumerate(rows):
        r["ev_doubt"], r["dir_stack"], r["side_stack"] = D.ev_doubt(r), i in st, i in ss
        r["ll_md"], r["ll_mk"] = ll(r["model_p"], r["y"]), ll(r["market_p"], r["y"])
    hyp = lambda fl: dict(
        H_A_model_minus_market_ll=dict(value=round(mean(fl, "ll_md") - mean(fl, "ll_mk"), 5) if fl else None,
                                       **boot_a3(fl, lambda z: mean(z, "ll_md") - mean(z, "ll_mk"))),
        H_B_won_minus_model=dict(value=round(mean(fl, "y") - mean(fl, "model_p"), 5) if fl else None,
                                 **boot_a3(fl, lambda z: mean(z, "y") - mean(z, "model_p"))))
    out = dict(status="DIAGNOSTIC_NOT_ADOPTED", threshold=D.EV_DOUBT, alpha_each=ALPHA_A3, registered_utc=A3_REGISTERED_UTC,
               as_of_utc=as_of.isoformat(), descriptive={})
    for name, rs in (("primary_sha_verified", [r for r in rows if r["sha_verified"]]), ("all_rows_including_unverified", rows)):
        out["descriptive"][name] = dict(
            EV_DOUBT=block([r for r in rs if r["ev_doubt"]], len(rs) or 1),
            NOT_EV_DOUBT=block([r for r in rs if not r["ev_doubt"]], len(rs) or 1),
            DIRECTIONAL_STACK_heuristic=block([r for r in rs if r["dir_stack"]], len(rs) or 1),
            SAME_SIDE_STACK_heuristic=block([r for r in rs if r["side_stack"]], len(rs) or 1))
    reg = aware(A3_REGISTERED_UTC)
    elig = [r for r in rows if r["sha_verified"] and r["ev_doubt"] and aware(r["card_receipt_utc"]) >= reg]
    out["not_enrolled_receipt_before_registration"] = sum(1 for r in rows if r["sha_verified"] and r["ev_doubt"]
                                                          and aware(r["card_receipt_utc"]) < reg)
    elig.sort(key=lambda r: (aware(r["tip_utc"]), r["game"], r["bet_type"], r["pick"]))
    games, cross = set(), None
    for i, r in enumerate(elig, 1):                  # first chronological crossing of BOTH thresholds freezes the cohort
        games.add(r["game"])
        if cross is None and i >= A3_STOP_ROWS and len(games) >= A3_STOP_GAMES:
            cross = aware(r["tip_utc"])
    deadline = aware(A3_DEADLINE_UTC)
    if cross is not None:
        cohort = [r for r in elig if aware(r["tip_utc"]) <= cross]
        hs = hyp(cohort)
        ok = (hs["H_A_model_minus_market_ll"].get("ci") or [0])[0] > 0 and \
             (hs["H_B_won_minus_model"].get("ci") or [0, 0])[1] < 0
        stage = dict(status="DECISION_COHORT_FROZEN", crossed_at_tip_utc=cross.isoformat(),
                     decision="BOTH_ENDPOINTS_PASS" if ok else "NOT_BOTH_PASS", **hs)
    elif as_of >= deadline:
        cohort = [r for r in elig if aware(r["tip_utc"]) < deadline]
        stage = dict(status="INCONCLUSIVE_DEADLINE_SHORTFALL", decision=None, **hyp(cohort))
    else:
        cohort = elig
        stage = dict(status="EXPLORATORY_BEFORE_STOP", decision=None, **hyp(cohort))
    out["decision_stage"] = dict(stage, rows=len(cohort), games=len({r["game"] for r in cohort}),
                                 stop=dict(rows=A3_STOP_ROWS, games=A3_STOP_GAMES, deadline_utc=A3_DEADLINE_UTC))
    return out


def boot_a3(rows, f):
    """A3 prereg bootstrap: game-clustered, seed SEED + 3 (20261209), REPS draws, two-sided 1 - ALPHA_A3.
    Same sparse-game guard for every endpoint: no interval under 5 games; EXPLORATORY under 30."""
    by = collections.defaultdict(list)
    for r in rows:
        by[r["game"]].append(r)
    keys = sorted(by)
    if len(keys) < 5:
        return dict(ci=None, games=len(keys), status="WITHHELD_UNDER_5_GAMES")
    rng, st = random.Random(SEED + 3), []
    for _ in range(REPS):
        st.append(f([x for k in (rng.choice(keys) for _ in keys) for x in by[k]]))
    st.sort()
    return dict(ci=[round(st[int(REPS * ALPHA_A3 / 2)], 5), round(st[int(REPS * (1 - ALPHA_A3 / 2)) - 1], 5)],
                games=len(keys), level=1 - ALPHA_A3,
                status="CONFIRMATORY_SIZE" if len(keys) >= 30 else "EXPLORATORY_UNDER_30_GAMES")


def aware(s):
    t = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
    if t.tzinfo is None:
        raise ValueError(f"timezone-naive time {s!r}")
    return t


def receipt_time(rc, card_sha):
    """Independent pre-tip receipt bound to the exact card bytes, or (None, reason). Drive createdTime alone is not
    enough: an overwritten file keeps its createdTime. The Drive connector exposes no md5, so the binding (A1.1) is:
    the card was downloaded by drive_file_id, drive_fileSize == card_bytes, the revisions list has exactly one entry,
    and drive_modifiedTime == drive_createdTime, all read at download time -> receipt = createdTime."""
    if rc.get("card_sha256") != card_sha:
        return None, "RECEIPT_CARD_SHA_MISMATCH"
    if rc.get("basis") != "drive_single_revision":
        return None, "RECEIPT_BASIS_UNBOUND"
    if str(rc.get("drive_fileSize")) != str(rc.get("card_bytes")):
        return None, "RECEIPT_SIZE_MISMATCH"
    if rc.get("drive_revisions") != 1 or aware(rc["drive_modifiedTime"]) != aware(rc["drive_createdTime"]):
        return None, "CARD_FILE_OVERWRITTEN_OR_REVISED"
    return aware(rc["drive_createdTime"]), None


# Amendment A2.1 (RECEIPT-TRUST-01, owner #57 c7448530490): a verify JSON is never trusted. Card hashes count as pushed
# before tip only after AUTHORITATIVE re-verification by sha_receipt.py (committed receipts bytes in the git object store
# + the GitHub server's push activity, strict cutoff). The verifier is loaded from --receipt-tool and pinned by SHA-256.
RECEIPT_TOOL_SHA256 = "ab2ce9c33ef7d37eeaec90c0a9d57682dfbbff25cb5fd22329d2d83d34a5cf43"


def load_receipt_tool(path):
    import importlib.util
    if hashlib.sha256(Path(path).read_bytes()).hexdigest() != RECEIPT_TOOL_SHA256:
        raise ValueError(f"receipt tool {path} does not match pinned SHA-256 {RECEIPT_TOOL_SHA256}")
    spec = importlib.util.spec_from_file_location("sha_receipt_pinned", path)
    mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
    return mod


def sha_pushed_before(tool, pointer_files, sha, t, repo_dir):
    """Earliest authoritatively re-verified push of sha strictly before t: (time or None, reasons)."""
    if not pointer_files:
        return None, ["NO_RECEIPT_POINTER"]
    if tool is None:
        return None, ["NO_RECEIPT_TOOL"]
    return tool.verified_before(pointer_files, sha, t, repo_dir)


def num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def valid(r):
    return (all(num(r.get(k)) and 0 < r[k] < 1 for k in ("model_p", "market_p"))
            and num(r.get("y")) and r["y"] in (0.0, 1.0) and bool(r.get("event_id")))


def card_index(path):
    """A3.1 row binding: (sport, game, bet_type, pick) -> (price, model_p, market_p) parsed from the hashed card bytes.
    Keys with conflicting values map to None (never bound)."""
    import ev_doubt as D
    idx = {}
    with open(path, newline="", encoding="utf-8") as fh:
        for c in csv.DictReader(fh):
            k = tuple((c.get(f) or "").strip() for f in ("sport", "game", "bet_type", "pick"))
            try:
                v = (D.parse_price(c.get("price")), float(c["model_p"]), float(c["market_p"]))
            except (KeyError, TypeError, ValueError):
                v = None
            idx[k] = v if k not in idx or idx[k] == v else None
    return idx


def bound(r, idx):
    v = idx.get(tuple(str(r.get(f) or "").strip() for f in ("sport", "game", "bet_type", "pick")), "MISSING")
    if v == "MISSING":
        return "ROW_NOT_IN_HASHED_CARD"
    if v is None:
        return "CARD_ROW_UNPARSEABLE_OR_CONFLICTING"
    if v[0] is None or v[0] != r.get("price") or abs(v[1] - r.get("model_p", -9)) > 1e-12 \
            or abs(v[2] - r.get("market_p", -9)) > 1e-12:
        return "ROW_FIELDS_DIFFER_FROM_HASHED_CARD"
    return None


def score(a):
    import ev_doubt as D
    as_of = aware(a.as_of) if a.as_of else dt.datetime.now(dt.timezone.utc)
    if sha256(a.params) != PARAMS_SHA256:
        raise ValueError("params file is not the frozen c1_params.json")
    P = json.loads(Path(a.params).read_text()); w = P["w"]
    cen, slates, grader, seen_files = collections.Counter(), [], collections.Counter(), set()
    cand = []                                               # (receipt, identity, row)
    for spec in a.slate:
        parts = spec.split(":")
        path, rpath, cpath = (parts + [None])[:3]
        h = sha256(path)
        if h in seen_files:
            cen["SLATE_FILE_DUPLICATE_DROPPED"] += 1; continue
        seen_files.add(h)
        R = json.loads(Path(path).read_text()); rc = json.loads(Path(rpath).read_text())
        date = rc["slate_date"]
        slates.append(dict(rows_sha256=h, receipt_sha256=sha256(rpath), date=date, basis=rc.get("basis")))
        if date <= FREEZE_DATE:
            cen["SLATE_NOT_AFTER_FREEZE"] += 1; continue
        if date > STOP_DATE:
            cen["SLATE_AFTER_STOP_DATE"] += 1; continue
        for c in R["grader_census"].values():
            grader.update(c)
        by_card = collections.defaultdict(list)
        for r in R["rows"]:
            by_card[r["card_sha256"]].append(r)
        if set(by_card) - {rc.get("card_sha256")}:
            cen["ROWS_FROM_CARD_WITHOUT_RECEIPT"] += sum(len(v) for k, v in by_card.items() if k != rc.get("card_sha256"))
        rec, why = receipt_time(rc, rc.get("card_sha256"))
        if why:
            cen[why] += len(by_card.get(rc.get("card_sha256"), [])); continue
        # A3.1: rows are re-derived from the original card bytes, never trusted as supplied in ROWS.json
        if not cpath:
            cen["CARD_BYTES_NOT_SUPPLIED"] += len(by_card.get(rc["card_sha256"], [])); continue
        if sha256(cpath) != rc["card_sha256"]:
            cen["CARD_BYTES_SHA_MISMATCH"] += len(by_card.get(rc["card_sha256"], [])); continue
        idx = card_index(cpath)
        ids = collections.defaultdict(list)
        for r in by_card.get(rc["card_sha256"], []):
            ids[(r["sport"], r["event_id"], r["bet_type"], r["pick"])].append(r)
        for k, rs in ids.items():
            if len({(x["price"], x["model_p"], x["market_p"]) for x in rs}) > 1:
                cen["IDENTITY_CONFLICT_IN_CARD"] += len(rs); continue
            cen["IDENTICAL_REPEAT_IN_CARD_DROPPED"] += len(rs) - 1
            r = rs[0]
            if not D.price_ok(r.get("price")):
                cen["INVALID_PRICE"] += 1; continue
            if not valid(r):
                cen["INVALID_PROBABILITY_OR_OUTCOME"] += 1; continue
            bw = bound(r, idx)
            if bw:
                cen[bw] += 1; continue
            if not r.get("tip_utc"):
                cen["NO_TIP_TIME"] += 1; continue
            if aware(r["tip_utc"]) <= rec:
                cen["TIP_NOT_AFTER_CARD_RECEIPT"] += 1; continue
            cand.append((rec, k, date, r))
    rows, first, receipt_reasons = [], {}, collections.Counter()
    tool = load_receipt_tool(a.receipt_tool) if a.receipt_tool else None
    for rec, k, date, r in sorted(cand, key=lambda x: (x[0], x[1])):   # snapshot policy: earliest receipted card wins
        if k in first:
            cen["LATER_REVISION_SAME_IDENTITY_DROPPED"] += 1; continue
        first[k] = rec
        r = dict(r, card_receipt_utc=rec.isoformat())
        sv, why = sha_pushed_before(tool, a.sha_verify, r["card_sha256"], aware(r["tip_utc"]), a.receipt_repo)
        cen["SHA_VERIFIED_BEFORE_TIP" if sv else "METADATA_ONLY_UNVERIFIED"] += 1
        if not sv:
            receipt_reasons.update(set(why))
        rows.append(dict(r, game=f'{r["sport"]}|{r["event_id"]}', p_c1=c1(w, r["model_p"], r["market_p"]), sha_verified=bool(sv),
                         first_half=r["bet"].startswith("1H_"), longshot=r["price"] >= LONGSHOT))
        cen["SCORED"] += 1
    n = len(rows)
    games = len({r["game"] for r in rows})
    stop = n >= STOP_ROWS and games >= STOP_GAMES
    out = dict(status="RESEARCH_ONLY_PAPER_0U", amendment="A3.1",
               c1="RETIRED_AS_EDGE_CHALLENGER / MARKET_ONLY_CONTROL (frozen w = 0: C1 == market on every row)",
               primary_question="frozen card model vs the card's no-vig DK market (paired, same rows)",
               params_sha256=PARAMS_SHA256, slates=slates, census=dict(+cen), grader_census=dict(grader),
               receipt_unverified_reasons=dict(receipt_reasons),
               stopping_rule=dict(rows=STOP_ROWS, games=STOP_GAMES, or_date=STOP_DATE, reached=stop,
                                  label="DECISION_SIZE" if stop else "EXPLORATORY"),
               primary_sha_verified=block([r for r in rows if r["sha_verified"]], n or 1),
               all_rows_including_metadata_only_unverified=block(rows, n or 1),
               diagnostics_fixed_universe={
                   "FIRST_HALF": block([r for r in rows if r["first_half"]], n or 1),
                   "FULL_GAME": block([r for r in rows if not r["first_half"]], n or 1),
                   "LONGSHOT_PRICE_GE_+400": block([r for r in rows if r["longshot"]], n or 1),
                   "NOT_LONGSHOT": block([r for r in rows if not r["longshot"]], n or 1),
                   "BY_SPORT": {s: block([r for r in rows if r["sport"] == s], n or 1) for s in sorted({r["sport"] for r in rows})}},
               ev_doubt_test=ev_doubt_test(rows, as_of))
    Path(a.out).write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps(dict(census=out["census"], n=n, games=games), indent=1))


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fit"); f.add_argument("--pool", required=True); f.add_argument("--through", required=True)
    f.add_argument("--out", required=True)
    s = sub.add_parser("score"); s.add_argument("--params", required=True); s.add_argument("--slate", action="append", required=True)
    s.add_argument("--out", required=True)
    s.add_argument("--sha-verify", action="append", default=[],
                   help="sha_receipt.py POINTER file(s); re-verified authoritatively, never trusted as written")
    s.add_argument("--receipt-tool", help="path to sha_receipt.py (must match RECEIPT_TOOL_SHA256)")
    s.add_argument("--receipt-repo", default=".", help="git checkout holding the receipts commits")
    s.add_argument("--as-of", help="UTC evaluation time for the A3 stop rule (default: now); pass it for reproducible runs")
    a = ap.parse_args(argv)
    fit(a) if a.cmd == "fit" else score(a)


if __name__ == "__main__":
    main()
