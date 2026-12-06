"""N2-CLV: does frozen N2's disagreement with DK predict DK's later price move? (PREREG_n2_clv.md + amendment R1) PAPER / 0u.

Amendment R1 (owner exact-code review #57 c7447929433): the first version accepted rows still PENDING a receipt and
predictions made after kickoff. Each window is now a triple LOCAL:PUBLIC:VERIFY and a row counts only if:
  * sha256(LOCAL) == PUBLIC.local_record_sha256 and git-blob(PUBLIC) == VERIFY.blob (record bound to the pushed bytes);
  * the row is in VERIFY.enrolled (server push receipt before kickoff) and has an exact gsis_id and 0 < p < 1;
  * key = (game_id, gsis_id, market, line); duplicate window files are dropped once; a key repeated inside one
    window with different values is CONFLICT (rejected), identical repeats are deduplicated.
A pair joins the SAME key in two consecutive windows (one deterministic pair per adjacent window interval):
  early.prediction_utc < early.push_utc < later.capture_utc < later.kickoff_utc, and the later row is ENROLLED too.
The same (game_id, gsis_id, market) captured in both windows at different lines is LINE_CHANGED (counted, not paired).
  move = p_later - p_early   (DK no-vig over probability, POWER_V1 as in the enrollment records)
  OLS:  move = a + b_rev * (0.5 - p_early) + b_model * (p_model - p_early)
Primary: b_model for N2 (p_n2) > 0, one-sided alpha = 0.05, game-clustered bootstrap (2,000 reps, seed 20261206);
rank-deficient draws are counted and skipped; > 5% skipped withholds the interval. P1R-B (p_b) is a control.
A positive move is not profitability and not closing value unless the later snapshot is verified as the close.

  pair --window LOCAL.json:PUBLIC.json:VERIFY.json [...] --out RESULT.json   (LOCAL holds prices: local only;
  commit only RESULT.json, which has counts and coefficients)
"""
import argparse, collections, datetime as dt, hashlib, json, random
from pathlib import Path

SEED, REPS = 20261206, 2000
STOP_PAIRS, STOP_GAMES = 300, 30


def t(s):
    x = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
    if x.tzinfo is None:
        raise ValueError("naive time")
    return x


def sha256(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def git_blob(p):
    b = Path(p).read_bytes()
    return hashlib.sha1(b"blob %d\0" % len(b) + b).hexdigest()


def window(spec, cen):
    """Verified rows of one window, keyed (game_id, gsis_id, market, line); None if the triple does not bind."""
    lp, pp, vp = spec.split(":")
    loc, pub, ver = (json.loads(Path(x).read_text()) for x in (lp, pp, vp))
    if sha256(lp) != pub.get("local_record_sha256"):
        cen["WINDOW_LOCAL_PUBLIC_HASH_MISMATCH"] += 1; return None
    if git_blob(pp) != ver.get("blob"):
        cen["WINDOW_PUBLIC_BLOB_MISMATCH"] += 1; return None
    if not ver.get("push_utc"):
        cen["WINDOW_NO_PUSH_RECEIPT"] += 1; return None
    push, pred = t(ver["push_utc"]), t(loc["prediction_utc"])
    if not pred < push:
        cen["WINDOW_PUSH_NOT_AFTER_PREDICTION"] += 1; return None
    enrolled = {(e["game_id"], e["player"], e["market"], str(e["line"])) for e in ver.get("enrolled", [])}
    rows, seen = {}, collections.defaultdict(set)
    for r in loc["rows"]:
        if (r["game_id"], r["player"], r["market"], str(r["line"])) not in enrolled:
            cen["ROW_NOT_ENROLLED"] += 1; continue
        if not r.get("gsis_id"):
            cen["ROW_NO_GSIS"] += 1; continue
        vals = (r.get("p_market"), r.get("p_n2"), r.get("p_b"))
        if not all(isinstance(v, (int, float)) and 0 < v < 1 for v in vals):
            cen["ROW_BAD_PROBABILITY"] += 1; continue
        k = (r["game_id"], r["gsis_id"], r["market"], float(r["line"]))
        seen[k].add(vals + (r["capture_utc"], r["kickoff_utc"]))
        rows[k] = dict(p=vals[0], n2=vals[1], pb=vals[2], cap=t(r["capture_utc"]), ko=t(r["kickoff_utc"]))
    for k, v in seen.items():
        if len(v) > 1:
            cen["ROW_CONFLICT_IN_WINDOW"] += 1; rows.pop(k)
    return dict(pred=pred, push=push, rows=rows)


def pairs(specs):
    cen, wins, shas = collections.Counter(), [], set()
    for s in specs:
        h = sha256(s.split(":")[0])
        if h in shas:                                 # the same LOCAL bytes supplied twice count once
            cen["WINDOW_DUPLICATE_FILE_DROPPED"] += 1; continue
        shas.add(h)
        w = window(s, cen)
        if w is not None:
            wins.append(w)
    by = collections.defaultdict(list)                # (game, gsis, market) -> [(window index, line, row)]
    wins.sort(key=lambda w: w["pred"])
    for i, w in enumerate(wins):
        for (g, gs, m, ln), r in w["rows"].items():
            by[(g, gs, m)].append((i, ln, r))
    out = []
    for (g, gs, m), xs in sorted(by.items()):
        idx = collections.defaultdict(dict)
        for i, ln, r in xs:
            idx[i][ln] = r
        ws = sorted(idx)
        for i, j in zip(ws, ws[1:]):                  # adjacent windows in which this prop was enrolled
            common = set(idx[i]) & set(idx[j])
            if not common:
                cen["LINE_CHANGED"] += 1; continue
            for ln in sorted(common):
                a, b = idx[i][ln], idx[j][ln]
                if not (wins[i]["push"] < b["cap"] < b["ko"] and a["cap"] < b["cap"]):
                    cen["NOT_EARLY_RECEIPT_BEFORE_LATER_CAPTURE_PREKICK"] += 1; continue
                out.append(dict(game=g, p0=a["p"], p1=b["p"], n2=a["n2"], pb=a["pb"]))
                cen["PAIRED"] += 1
    return out, cen


def design(rows, key):
    import numpy as np
    X = np.array([[1.0, 0.5 - r["p0"], r[key] - r["p0"]] for r in rows]); y = np.array([r["p1"] - r["p0"] for r in rows])
    return X, y


def ols(rows, key):
    import numpy as np
    X, y = design(rows, key)
    return np.linalg.lstsq(X, y, rcond=None)[0]


def boot(rows, key):
    import numpy as np
    by = collections.defaultdict(list)
    for r in rows:
        by[r["game"]].append(r)
    keys = sorted(by)
    if len(keys) < 5 or len(rows) < 10:
        return dict(ci=None, status="WITHHELD_UNDER_5_GAMES_OR_10_PAIRS", games=len(keys))
    rng, st, skipped = random.Random(SEED), [], 0
    for _ in range(REPS):
        z = [x for k in (rng.choice(keys) for _ in keys) for x in by[k]]
        X, y = design(z, key)
        if np.linalg.matrix_rank(X) < 3:
            skipped += 1; continue
        st.append(float(np.linalg.lstsq(X, y, rcond=None)[0][2]))
    if skipped > 0.05 * REPS:
        return dict(ci=None, status="WITHHELD_RANK_DEFICIENT_DRAWS", skipped=skipped, games=len(keys))
    st.sort(); n = len(st)
    return dict(one_sided_lower_95=round(st[int(n * 0.05)], 4), ci90=[round(st[int(n * 0.05)], 4), round(st[int(n * 0.95) - 1], 4)],
                games=len(keys), rank_deficient_draws_skipped=skipped,
                status="CONFIRMATORY_SIZE" if len(keys) >= STOP_GAMES and len(rows) >= STOP_PAIRS
                else "EXPLORATORY_BELOW_STOPPING_RULE")


def main(argv=None):
    import numpy as np
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("pair"); p.add_argument("--window", action="append", required=True); p.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    rows, cen = pairs(a.window)
    res = dict(status="RESEARCH_ONLY_PAPER_0U", amendment="R1", census=dict(cen), n_pairs=len(rows),
               games=len({r["game"] for r in rows}))
    if not rows:
        res["result"] = "ZERO_VERIFIED_PAIRS"
    elif len(rows) >= 10:
        for name, key in (("N2", "n2"), ("P1R_B_control", "pb")):
            if np.linalg.matrix_rank(design(rows, key)[0]) < 3:
                res[name] = dict(status="WITHHELD_RANK_DEFICIENT"); continue
            b = ols(rows, key)
            res[name] = dict(a=round(float(b[0]), 5), b_rev=round(float(b[1]), 4), b_model=round(float(b[2]), 4), boot=boot(rows, key))
    Path(a.out).write_text(json.dumps(res, indent=1) + "\n")
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
