"""MC1: DK cross-market consistency (PREREG_nfl_mc1.md + amendments A1, A2). PAPER / 0u.

fitmap : spread -> no-vig home-ML mapping from nflverse 2018-22 closing lines (A1; NFLVERSE_NOT_DRAFTKINGS: a
         historical market benchmark, NOT DraftKings' own relationship).
flag   : one DK capture + REQUIRED receipt -> flags (LOCAL, with prices) + public counts (no prices).
         Fails closed (A2): receipt SHA-256 must match the file, book must be DraftKings, every row used must carry a
         capture time before kickoff, quote skew within a game <= 30 min, conflicting duplicate quotes quarantine
         the game-family.
score  : LOCAL flags (one or more snapshots) + nflverse results -> per family: deduplicated flags (first capture of
         each game/family/market/side), distinct games, win rate, flat-1u ROI at the captured DK price, mean(y - p)
         under power / multiplicative / Shin de-vig, centred game-cluster bootstrap p-value.
Capture convention: Spread/Moneyline over_price = HOME, under_price = AWAY; Spread line = HOME spread.
"""
import argparse
import csv
import hashlib
import json
import math
import os
import random
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from statistics import NormalDist
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "nfl_leans"))
from leans import abbr, devig_power, implied  # frozen L1 helpers (27868628), read-only use

TT_TOL, ML_TOL, LADDER_TOL = 1.5, 0.04, 0.04
MONO_TOL_TWO_SIDED, MONO_TOL_RAW = 0.01, 0.02
MAX_SKEW_MIN = 30
MIN_GAMES_TEST = 20
PREREG_FREEZE_UTC = datetime(2026, 12, 6, 15, 30, tzinfo=ZoneInfo("UTC"))  # A3: upper bound on the A3 commit time
GAME_WINDOW_DAYS = 8  # A3: matched game must fall on capture_date .. capture_date + 8 days  # A2 item 6: no p-value below 20 distinct games
SD_TOTAL, SD_TEAM = 13.855, 9.619  # frozen L1 GAME SDs (27868628)
KEY_SPREADS = {3.0, 7.0}
FAMILIES = ("TT_SUM", "ML_SPREAD", "LADDER")
CT, ET = ZoneInfo("America/Chicago"), ZoneInfo("America/New_York")
N = NormalDist()


def f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


# ------------------------------------------------------------------ de-vig (sensitivity set)
def devig_mult(p1, p2):
    return p1 / (p1 + p2)


def devig_shin(p1, p2):
    s = p1 + p2
    lo, hi = 0.0, 0.5
    for _ in range(100):  # z s.t. Shin probabilities sum to 1
        z = (lo + hi) / 2
        q = [(math.sqrt(z * z + 4 * (1 - z) * p * p / s) - z) / (2 * (1 - z)) for p in (p1, p2)]
        lo, hi = (z, hi) if sum(q) > 1 else (lo, z)
    return q[0] / sum(q)


def novig_all(o, u):
    p1, p2 = implied(o), implied(u)
    return dict(power=devig_power(p1, p2), mult=devig_mult(p1, p2), shin=devig_shin(p1, p2))


# ------------------------------------------------------------------ A1 mapping
def cmd_fitmap(a):
    import numpy as np
    rows = [r for r in csv.DictReader(open(a.games)) if r["game_type"] == "REG" and 2018 <= int(r["season"]) <= 2022
            and r["home_moneyline"] and r["away_moneyline"] and r["spread_line"]]
    by = defaultdict(list); xs, ys = [], []
    for r in rows:
        s = -float(r["spread_line"])
        p = devig_power(implied(r["home_moneyline"]), implied(r["away_moneyline"]))
        by[s].append(p); xs.append(s); ys.append(p)
    X, Y = np.array(xs), np.array(ys)
    c, *_ = np.linalg.lstsq(np.c_[np.ones_like(X), X, X ** 3], np.log(Y / (1 - Y)), rcond=None)
    table = {str(k): round(sum(v) / len(v), 4) for k, v in sorted(by.items()) if len(v) >= a.min_n}
    json.dump(dict(source="nflverse games.csv closing lines 2018-2022 REG (NFLVERSE_NOT_DRAFTKINGS)", n=len(rows),
                   min_n=a.min_n, table=table, logistic=[float(x) for x in c]), open(a.out, "w"), indent=1)


def map_p(M, s):
    k = str(float(s))
    if k in M["table"]:
        return M["table"][k], "TABLE"
    b0, b1, b2 = M["logistic"]
    return 1 / (1 + math.exp(-(b0 + b1 * s + b2 * s ** 3))), "LOGISTIC"


# ------------------------------------------------------------------ integrity (A2)
def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for b in iter(lambda: fh.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def kickoffs(games_path, season):
    """(home, away) -> list of (kickoff, week, game_id); teams can meet twice in a season."""
    K = defaultdict(list)
    for r in csv.DictReader(open(games_path)):
        if r["season"] == str(season) and r["gametime"]:
            ko = datetime.strptime(r["gameday"] + " " + r["gametime"], "%Y-%m-%d %H:%M").replace(tzinfo=ET)
            K[(abbr(r["home_team"]), abbr(r["away_team"]))].append((ko, r["week"], r["game_id"]))
    return K


def match_game(K, home, away, capture_date):
    d0 = datetime.strptime(capture_date, "%Y-%m-%d").replace(tzinfo=CT)
    hits = [k for k in K.get((home, away), []) if d0 <= k[0] < d0 + timedelta(days=GAME_WINDOW_DAYS)]
    return hits[0] if len(hits) == 1 else None


def parse_utc(x):
    """Timezone-aware ISO-8601 only; naive or unparseable -> None."""
    try:
        t = datetime.fromisoformat(str(x).replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo is not None else None


def check_receipt(path, receipt, drive_meta=None, exploratory=False):
    """A3 receipt chronology. Returns the receipt time (aware UTC) or raises SystemExit(reason)."""
    if not receipt:
        raise SystemExit("RECEIPT_REQUIRED")
    if receipt.get("capture_file_sha256") != sha256(path):
        raise SystemExit("RECEIPT_SHA256_MISMATCH")
    if receipt.get("book") != "DraftKings":
        raise SystemExit("BOOK_NOT_DRAFTKINGS")
    recv = parse_utc(receipt.get("file_receipt_utc"))
    if recv is None:
        raise SystemExit("RECEIPT_TIME_MISSING_OR_NAIVE")
    try:
        cd = datetime.strptime(receipt.get("capture_date", ""), "%Y-%m-%d").date()
    except ValueError:
        raise SystemExit("CAPTURE_DATE_INVALID")
    if recv.astimezone(CT).date() != cd:
        raise SystemExit("CAPTURE_DATE_NOT_RECEIPT_DATE_CT")
    if not exploratory:
        if not drive_meta:
            raise SystemExit("DRIVE_META_REQUIRED_FOR_COUNTED_RUN")
        if drive_meta.get("id") != receipt.get("drive_file_id") or parse_utc(drive_meta.get("createdTime")) != recv:
            raise SystemExit("RECEIPT_NOT_MATCHING_DRIVE_SERVER_TIME")
        if str(drive_meta.get("fileSize")) != str(os.path.getsize(path)):
            raise SystemExit("DRIVE_SIZE_MISMATCH")
        if recv <= PREREG_FREEZE_UTC:
            raise SystemExit("CAPTURE_NOT_AFTER_PREREG")
    return recv


def row_time(r, capture_date):
    t = (r.get("capture_time_ct") or "").strip()
    try:
        return datetime.strptime(capture_date + " " + t, "%Y-%m-%d %I:%M %p").replace(tzinfo=CT)
    except ValueError:
        return None


def side_team(token, home, away):
    t = abbr(token)
    if t in (home, away):
        return t
    hits = [x for x in (home, away) if x.startswith(token.strip().upper())]
    return hits[0] if len(hits) == 1 else None


def dedupe(rows, keyf):
    """Identical duplicates collapse; conflicting ones -> None (caller quarantines)."""
    by = defaultdict(set)
    for r in rows:
        by[keyf(r)].add((r["line"], r["over_price"], r["under_price"]))
    out = {}
    for k, v in by.items():
        out[k] = None if len(v) > 1 else dict(zip(("line", "over_price", "under_price"), next(iter(v))))
    return out


def two(q):
    if not q or not q.get("over_price") or not q.get("under_price"):
        return None
    return novig_all(q["over_price"], q["under_price"])


def implied_mean(line, p_over, sd):
    """Mean implied by a median-style line and its no-vig over probability under a normal (A2 TT juice control)."""
    p = min(max(p_over, 1e-4), 1 - 1e-4)
    return line + sd * N.inv_cdf(p)


# ------------------------------------------------------------------ flag
def flag_file(path, M, receipt, K, drive_meta=None, exploratory=False):
    census, flags, quarantine = Counter(), [], []
    recv = check_receipt(path, receipt, drive_meta, exploratory)
    cap_date = receipt["capture_date"]
    games = defaultdict(list)
    with open(path, newline="") as fh:
        for r in csv.DictReader(fh):
            if not r.get("player"):
                games[r["game"]].append(r)
    for game, rows in games.items():
        if " @ " not in game:
            census["UNPARSEABLE_GAME"] += 1; continue
        aw, hm = game.split(" @ ")
        home, away = abbr(hm), abbr(aw)
        ko = match_game(K, home, away, cap_date)
        if ko is None:
            census["NO_UNIQUE_GAME_MATCH"] += 1; quarantine.append((game, "NO_UNIQUE_GAME_MATCH")); continue
        if any((r.get("book") or "DraftKings") != "DraftKings" for r in rows):
            census["ROW_BOOK_NOT_DK"] += 1; quarantine.append((game, "ROW_BOOK_NOT_DK")); continue
        ts = [row_time(r, cap_date) for r in rows]
        if any(t is None for t in ts):
            census["ROW_TIME_MISSING"] += 1; quarantine.append((game, "ROW_TIME_MISSING")); continue
        utc_cols = [c for c in ("capture_time_utc", "captured_at_utc") if c in rows[0]]
        if utc_cols:
            tu = [parse_utc(r[utc_cols[0]]) for r in rows]
            if any(u is None or abs((u - t).total_seconds()) > 90 for u, t in zip(tu, ts)):
                census["ROW_UTC_CT_MISMATCH"] += 1; quarantine.append((game, "ROW_UTC_CT_MISMATCH")); continue
        if max(ts) > recv:
            census["ROW_AFTER_RECEIPT"] += 1; quarantine.append((game, "ROW_AFTER_RECEIPT")); continue
        if recv >= ko[0]:
            census["NOT_PRE_KICKOFF"] += 1; quarantine.append((game, "NOT_PRE_KICKOFF")); continue
        if (max(ts) - min(ts)) > timedelta(minutes=MAX_SKEW_MIN):
            census["QUOTE_SKEW"] += 1; quarantine.append((game, "QUOTE_SKEW")); continue
        mk = defaultdict(list)
        for r in rows:
            mk[r["market"]].append(r)
        main = dedupe([r for r in rows if r["market"] in ("Spread", "Total", "Moneyline")], lambda r: r["market"])
        tt_rows = dedupe([r for r in mk.get("Team Total", [])], lambda r: side_team(r["team"], home, away))
        tot, spr, ml = main.get("Total"), main.get("Spread"), main.get("Moneyline")
        base = dict(game=game, home=home, away=away, game_id=ko[2])

        # TT_SUM (A2: juice-controlled implied means)
        if main.get("Total", 0) is None or any(tt_rows.get(t, 0) is None for t in (home, away)):
            census["TT_SUM_DUPLICATE_CONFLICT"] += 1; quarantine.append((game, "TT_SUM_DUPLICATE_CONFLICT"))
        elif tot and f(tot["line"]) is not None and home in tt_rows and away in tt_rows and two(tot) \
                and all(two(tt_rows[t]) for t in (home, away)):
            census["TT_SUM_EVALUATED"] += 1
            mu_t = implied_mean(f(tot["line"]), two(tot)["power"], SD_TOTAL)
            mu_tt = sum(implied_mean(f(tt_rows[t]["line"]), two(tt_rows[t])["power"], SD_TEAM) for t in (home, away))
            gap = mu_tt - mu_t
            if abs(gap) >= TT_TOL:
                side = "OVER" if gap > 0 else "UNDER"
                p = two(tot)
                flags.append(dict(base, family="TT_SUM", kind="TT_SUM", market="Total", line=f(tot["line"]), side=side,
                                  gap=round(gap, 2), p_novig={k: round(v if side == "OVER" else 1 - v, 4) for k, v in p.items()},
                                  price=tot["over_price"] if side == "OVER" else tot["under_price"]))
        else:
            census["TT_SUM_NO_DATA"] += 1

        # ML_SPREAD
        if main.get("Spread", 0) is None or main.get("Moneyline", 0) is None:
            census["ML_SPREAD_DUPLICATE_CONFLICT"] += 1; quarantine.append((game, "ML_SPREAD_DUPLICATE_CONFLICT"))
        elif spr and ml and f(spr["line"]) is not None and two(ml):
            p = two(ml)
            p_map, how = map_p(M, f(spr["line"]))
            census["ML_SPREAD_EVALUATED"] += 1; census["ML_SPREAD_MAP_" + how] += 1
            d = p["power"] - p_map
            if abs(d) >= ML_TOL:
                side = "AWAY" if d > 0 else "HOME"
                flags.append(dict(base, family="ML_SPREAD", kind="ML_SPREAD", market="Moneyline",
                                  home_spread=f(spr["line"]), side=side, diff=round(d, 4), map=how,
                                  p_novig={k: round(v if side == "HOME" else 1 - v, 4) for k, v in p.items()},
                                  price=ml["over_price"] if side == "HOME" else ml["under_price"]))
        else:
            census["ML_SPREAD_NO_DATA"] += 1

        # LADDER (A2: direction fixed, tolerances, one-sided raw rungs, key-number guard)
        alts = [m for m in mk if m.lower().startswith("alt") and "team" not in m.lower()
                and ("spread" in m.lower() or m.lower().endswith("total"))]
        if not alts:
            census["LADDER_NO_DATA"] += 1
        for m in alts:
            is_spread = "spread" in m.lower()
            q = dedupe(mk[m], lambda r: r["line"])
            if any(v is None for v in q.values()):
                census["LADDER_DUPLICATE_CONFLICT"] += 1; quarantine.append((game, m + "_DUPLICATE_CONFLICT")); continue
            rungs = sorted(((f(k), v) for k, v in q.items() if f(k) is not None), key=lambda x: x[0])
            census["LADDER_EVALUATED_MARKETS"] += 1
            all_two = all(two(v) for _, v in rungs)
            # P(over L) falls as L rises; P(home covers with home line L) rises as L rises
            pr = [(ln, (two(v)["power"] if all_two else implied(v["over_price"])), v) for ln, v in rungs if v.get("over_price")]
            tol = MONO_TOL_TWO_SIDED if all_two else MONO_TOL_RAW
            for (l1, p1, v1), (l2, p2, v2) in zip(pr, pr[1:]):
                bad = (p2 < p1 - tol) if is_spread else (p2 > p1 + tol)
                if not bad:
                    continue
                # cheap legs: totals -> OVER at l1 and UNDER at l2; spreads -> HOME at l2 and AWAY at l1
                legs = ((l1, "OVER", v1, "over"), (l2, "UNDER", v2, "under")) if not is_spread else \
                       ((l2, "HOME", v2, "over"), (l1, "AWAY", v1, "under"))
                for ln, side, v, which in legs:
                    if not v.get(which + "_price"):
                        continue
                    pn = two(v)
                    pv = {k: round(x if which == "over" else 1 - x, 4) for k, x in pn.items()} if pn else \
                         {k: round(implied(v[which + "_price"]), 4) for k in ("power", "mult", "shin")}
                    flags.append(dict(base, family="LADDER", kind="MONOTONICITY", market=m, line=ln, side=side,
                                      p_basis="NOVIG" if pn else "RAW_ONE_SIDED", p_novig=pv,
                                      price=v[which + "_price"]))
            main_q = spr if is_spread else tot
            if main_q and f(main_q["line"]) is not None and two(main_q) and all_two:
                L0 = f(main_q["line"])
                lo = [x for x in pr if x[0] < L0]; hi = [x for x in pr if x[0] > L0]
                if lo and hi:
                    (la, pa, _), (lb, pb, _) = lo[-1], hi[0]
                    crosses_key = is_spread and any(la <= s <= lb for k in KEY_SPREADS for s in (k, -k))
                    if lb - la > 1.0 or crosses_key:
                        census["LADDER_MAIN_NOT_TESTED_WIDE_OR_KEY"] += 1
                        continue
                    interp = pa + (pb - pa) * (L0 - la) / (lb - la)
                    pm = two(main_q)
                    if abs(pm["power"] - interp) >= LADDER_TOL:
                        over_cheap = pm["power"] < interp
                        side = ("HOME" if is_spread else "OVER") if over_cheap else ("AWAY" if is_spread else "UNDER")
                        flags.append(dict(base, family="LADDER", kind="MAIN_OFF_LADDER", market="Spread" if is_spread else "Total",
                                          line=L0, side=side, p_basis="NOVIG",
                                          p_novig={k: round(v if over_cheap else 1 - v, 4) for k, v in pm.items()},
                                          price=main_q["over_price"] if over_cheap else main_q["under_price"]))
    return flags, census, quarantine


def cmd_flag(a):
    M = json.load(open(a.map))
    rec = json.load(open(a.receipt))
    K = kickoffs(a.games, a.season)
    dm = json.load(open(a.drive_meta)) if a.drive_meta else None
    flags, census, quarantine = flag_file(a.capture, M, rec, K, dm, a.exploratory)
    for x in flags:
        x["capture_file_sha256"] = rec["capture_file_sha256"]; x["file_receipt_utc"] = rec["file_receipt_utc"]
    meta = dict(capture=os.path.basename(a.capture), receipt=rec,
                status="PAPER_0U_MC1_EXPLORATORY_NOT_COUNTED" if a.exploratory else "PAPER_0U_MC1")
    json.dump(dict(meta, flags=flags, census=census, quarantine=quarantine), open(a.out_local, "w"), indent=1)
    pub = [{k: v for k, v in x.items() if k not in ("price", "p_novig", "diff")} for x in flags]
    json.dump(dict(meta, flag_counts=Counter(x["family"] for x in flags), census=census, quarantine=quarantine,
                   flags=pub), open(a.out_public, "w"), indent=1)
    print(json.dumps(dict(flag_counts=Counter(x["family"] for x in flags), census=census, quarantine=quarantine)))


# ------------------------------------------------------------------ score
def outcome(fl, g):
    hs, as_ = f(g["home_score"]), f(g["away_score"])
    if hs is None or as_ is None:
        return None
    if fl["market"] == "Moneyline":
        return "PUSH" if hs == as_ else int((hs > as_) == (fl["side"] == "HOME"))
    if "total" in fl["market"].lower():
        t = hs + as_
        return "PUSH" if t == fl["line"] else int((t > fl["line"]) == (fl["side"] == "OVER"))
    m = hs - as_ + fl["line"] if fl["side"] == "HOME" else -(hs - as_) - fl["line"]
    return "PUSH" if m == 0 else int(m > 0)


def payout(price):
    a = float(price)
    return a / 100 if a > 0 else 100 / -a


def cmd_score(a):
    G = {}
    for r in csv.DictReader(open(a.games)):
        if r["season"] == str(a.season):
            G[r["game_id"]] = r
    seen, rows = set(), []
    docs = [json.load(open(p)) for p in a.flags]
    bad = [d["capture"] for d in docs if d.get("status") != "PAPER_0U_MC1"]
    if bad:
        raise SystemExit("EXPLORATORY_OR_UNKNOWN_STATUS_NOT_COUNTED: " + ", ".join(bad))
    for d in sorted(docs, key=lambda d: parse_utc(d["receipt"]["file_receipt_utc"])):
        for fl in d["flags"]:
            key = (fl["game"], fl["family"], fl["kind"], fl["market"], fl["side"], fl.get("line"))
            if key in seen:
                continue  # first qualifying capture only (A2)
            seen.add(key)
            g = G.get(fl.get("game_id"))
            rows.append(dict(fl, y=outcome(fl, g) if g else None))
    out = dict(status="MC1_SCORE_PAPER_0U", season=a.season, alpha=round(0.05 / 3, 5), families={})
    for fam in FAMILIES:
        fr = [r for r in rows if r["family"] == fam]
        ok = [r for r in fr if r["y"] in (0, 1)]
        res = dict(n_flagged=len(fr), n_scored=len(ok), distinct_games=len({r["game"] for r in ok}),
                   n_push=sum(r["y"] == "PUSH" for r in fr), n_unsettled=sum(r["y"] is None for r in fr))
        if ok:
            res["win_rate"] = round(sum(r["y"] for r in ok) / len(ok), 4)
            res["roi_flat_1u_at_captured_price"] = round(sum((payout(r["price"]) if r["y"] else -1) for r in ok) / len(ok), 4)
            byg = defaultdict(list)
            for r in ok:
                byg[r["game"]].append(r)
            keys = list(byg)
            for meth in ("power", "mult", "shin"):
                vals = {k: [r["y"] - r["p_novig"][meth] for r in v] for k, v in byg.items()}
                n = sum(len(v) for v in vals.values())
                mean = sum(sum(v) for v in vals.values()) / n
                rnd = random.Random(20261206); ge = 0
                for _ in range(2000):  # centred game-cluster bootstrap under H0: mean = 0
                    s = [rnd.choice(keys) for _ in keys]
                    xs = [x - mean for k in s for x in vals[k]]
                    ge += (sum(xs) / len(xs)) >= mean
                res[f"mean_y_minus_p_{meth}"] = round(mean, 4)
                res[f"p_one_sided_{meth}"] = round((ge + 1) / 2001, 4) if len(keys) >= MIN_GAMES_TEST else "NOT_TESTED_FEW_GAMES"
            signs = {res[f"mean_y_minus_p_{m}"] > 0 for m in ("power", "mult", "shin")}
            res["devig_sensitive"] = len(signs) > 1
            res["underpowered"] = len(ok) < 100
        out["families"][fam] = res
    json.dump(out, open(a.out, "w"), indent=1)
    print(json.dumps(out, indent=1))


def main(argv=None):
    p = argparse.ArgumentParser(); s = p.add_subparsers(dest="cmd", required=True)
    m = s.add_parser("fitmap"); m.add_argument("--games", required=True); m.add_argument("--min-n", type=int, default=20)
    m.add_argument("--out", required=True)
    fl = s.add_parser("flag"); fl.add_argument("--capture", required=True); fl.add_argument("--receipt", required=True)
    fl.add_argument("--games", required=True); fl.add_argument("--season", type=int, default=2026)
    fl.add_argument("--map", required=True); fl.add_argument("--out-local", required=True)
    fl.add_argument("--out-public", required=True)
    fl.add_argument("--drive-meta", help="Drive search/metadata JSON for this file: id, createdTime, fileSize")
    fl.add_argument("--exploratory", action="store_true", help="skip Drive/prereg chronology; output NOT_COUNTED")
    sc = s.add_parser("score"); sc.add_argument("--flags", nargs="+", required=True)
    sc.add_argument("--games", required=True); sc.add_argument("--season", type=int, required=True)
    sc.add_argument("--out", required=True)
    a = p.parse_args(argv)
    {"fitmap": cmd_fitmap, "flag": cmd_flag, "score": cmd_score}[a.cmd](a)


if __name__ == "__main__":
    main()
