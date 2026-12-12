"""D1: NFL team totals and alternate spreads/totals derived from DK's own main lines (PAPER / 0u / SHADOW).

Market-anchored, empirical-neighbour pricer (PREREG_d1.md). For a DK main home spread h and total T:
  s = -h (expected home margin), home implied team total = (T + s) / 2, away = (T - s) / 2.
  * Alt spread (home line a): P(home margin > -a) from TRAIN games whose closing spread_line is within BW of s,
    mirrored (margin -> -margin, s -> -s) to use both sides; margins are NOT shifted, so 3/7/10 mass is kept.
  * Alt total (line L): P(total > L) from TRAIN games with total_line within BW of T (unshifted).
  * Team total (line L): P(points > L) from TRAIN team-games with implied team total within BW_TT of the target.
  Bandwidth grows over a fixed ladder until >= MIN_N neighbours, else NO_MODEL. Whole lines: P(push) is
  removed and the rest renormalised.
TRAIN = nflverse games 2010-2022 (REG + POST) with spread_line, total_line and final scores.
Reference (incumbent): normal margin SD 13.5 / total SD 13.0 (runit_nfl constants); team total has no incumbent.
Alt totals: on the 2023-25 holdout every empirical variant lost to the normal SD 13.0 (unshifted 0.62084, shifted
0.6200-0.6204 vs normal 0.61886 log loss), so D1 prices alt totals with the incumbent normal and claims nothing there;
the holdout was used for that choice (development, not evidence).

DK capture convention (as MC1): Spread / Alternate Spread line = HOME line, over_price = HOME, under_price = AWAY;
Total / Alternate Total over/under; Team Total / Alternate Team Total carry the team abbreviation.

  holdout      --games games.csv --out OUT.json                   (2023-25 calibration on synthetic lines)
  exploratory  --games G --capture CSV [--capture CSV ...] --espn JSON [...] --out OUT.json   (not counted)
  forward      --games G --capture CSV --receipt RECEIPT.json --out-local L --out-public P   (shadow record)
"""
import argparse, bisect, csv, datetime as dt, hashlib, json, math, random, statistics as st
from collections import defaultdict
from pathlib import Path
from zoneinfo import ZoneInfo

TRAIN = range(2010, 2023)
HOLD = range(2023, 2026)
BW_LADDER = (1.0, 1.5, 2.0, 3.0)
BW_TT_LADDER = (0.75, 1.0, 1.5, 2.0)
MIN_N = 150
SD_MARGIN_REF, SD_TOTAL_REF = 13.5, 13.0
Phi = lambda z: 0.5 * (1 + math.erf(z / math.sqrt(2)))


def load_games(path, seasons):
    out = []
    for r in csv.DictReader(open(path)):
        try:
            if int(r["season"]) not in seasons or not r["home_score"] or not r["spread_line"] or not r["total_line"]:
                continue
            out.append(dict(season=int(r["season"]), week=int(r["week"]), game_id=r["game_id"],
                            s=float(r["spread_line"]), T=float(r["total_line"]),
                            hp=int(float(r["home_score"])), ap=int(float(r["away_score"]))))
        except (ValueError, KeyError):
            continue
    return out


def train_fingerprint(train):
    return hashlib.sha256(json.dumps(sorted((g["game_id"], g["s"], g["T"], g["hp"], g["ap"]) for g in train)).encode()).hexdigest()


TRAIN_FINGERPRINT = "33b63e2b95142253a5b34b431c0f9b77572aba4b0e33a22db5b76ef53ce71c00"   # nflverse games 2010-22, fixed at freeze (PREREG_d1.md)


class Model:
    def __init__(self, train):
        sp = [(g["s"], g["hp"] - g["ap"]) for g in train] + [(-g["s"], g["ap"] - g["hp"]) for g in train]
        self.sp = sorted(sp)
        self.tot = sorted((g["T"], g["hp"] + g["ap"]) for g in train)
        self.tt = sorted([((g["T"] + g["s"]) / 2, g["hp"]) for g in train] + [((g["T"] - g["s"]) / 2, g["ap"]) for g in train])
        self.n_train_games = len(train)

    @staticmethod
    def _nbrs(arr, x, ladder):
        keys = [a for a, _ in arr]
        for bw in ladder:
            lo, hi = bisect.bisect_left(keys, x - bw), bisect.bisect_right(keys, x + bw)
            if hi - lo >= MIN_N:
                return [v for _, v in arr[lo:hi]], bw
        return None, None

    @staticmethod
    def _p(vals, line):
        n = len(vals); over = sum(v > line for v in vals); push = sum(v == line for v in vals)
        if push == n:
            return None, 1.0
        return over / (n - push), push / n

    def alt_spread(self, h_main, a):
        """P(home covers home line a | main home spread h_main), push-excluded."""
        v, bw = self._nbrs(self.sp, -h_main, BW_LADDER)
        return (None, None, None) if v is None else (*self._p(v, -a), bw)

    def alt_total(self, T, L):
        v, bw = self._nbrs(self.tot, T, BW_LADDER)
        return (None, None, None) if v is None else (*self._p(v, L), bw)

    def team_total(self, it, L):
        v, bw = self._nbrs(self.tt, it, BW_TT_LADDER)
        return (None, None, None) if v is None else (*self._p(v, L), bw)


def ref_p(mu, sd, line):
    """Normal reference with continuity; whole lines push-excluded."""
    if line == int(line):
        po = 1 - Phi((line + 0.5 - mu) / sd); pp = Phi((line + 0.5 - mu) / sd) - Phi((line - 0.5 - mu) / sd)
        return po / (1 - pp)
    return 1 - Phi((line - mu) / sd)


def ll(p, y):
    p = min(max(p, 1e-4), 1 - 1e-4); return -(y * math.log(p) + (1 - y) * math.log(1 - p))


def holdout(a):
    M = Model(load_games(a.games, TRAIN)); H = load_games(a.games, HOLD)
    rows = defaultdict(list)
    for g in H:
        h = -g["s"]; m = g["hp"] - g["ap"]; t = g["hp"] + g["ap"]
        for k in (-10.5, -7.5, -6.5, -3.5, -2.5, -0.5, 0.5, 2.5, 3.5, 6.5, 7.5, 10.5):
            al = h + k                                    # home alt line
            if -al == m:
                continue
            p, _, _ = M.alt_spread(h, al)
            if p is not None:
                rows["alt_spread"].append((p, ref_p(g["s"], SD_MARGIN_REF, -al), float(m > -al)))
            L = g["T"] + k
            if L == t:
                continue
            p, _, _ = M.alt_total(g["T"], L)
            if p is not None:
                rows["alt_total"].append((p, ref_p(g["T"], SD_TOTAL_REF, L), float(t > L)))
        for it, pts in (((g["T"] + g["s"]) / 2, g["hp"]), ((g["T"] - g["s"]) / 2, g["ap"])):
            for k in (-6.5, -3.5, -0.5, 0.5, 3.5, 6.5):
                L = math.floor(it) + k if k < 0 else math.floor(it) + k
                if L == pts:
                    continue
                p, _, _ = M.team_total(it, L)
                if p is not None:
                    rows["team_total"].append((p, None, float(pts > L)))
    rep = {}
    for fam, rs in rows.items():
        d = dict(n=len(rs), ll_d1=round(st.fmean(ll(p, y) for p, _, y in rs), 5),
                 brier_d1=round(st.fmean((p - y) ** 2 for p, _, y in rs), 5),
                 mean_p=round(st.fmean(p for p, _, _ in rs), 4), hit=round(st.fmean(y for *_, y in rs), 4))
        if rs[0][1] is not None:
            d.update(ll_normal_ref=round(st.fmean(ll(r, y) for _, r, y in rs), 5),
                     brier_normal_ref=round(st.fmean((r - y) ** 2 for _, r, y in rs), 5))
        bins = defaultdict(list)
        for p, _, y in rs:
            bins[min(int(p * 10), 9)].append((p, y))
        d["calibration_deciles"] = {str(b): [len(v), round(st.fmean(p for p, _ in v), 3), round(st.fmean(y for _, y in v), 3)]
                                    for b, v in sorted(bins.items())}
        rep[fam] = d
    out = dict(status="RESEARCH_ONLY_PAPER_0U", train_games=M.n_train_games, holdout_games=len(H),
               note="synthetic lines around nflverse closing lines; calibration only, no DK prices", families=rep)
    json.dump(out, open(a.out, "w"), indent=1); print(json.dumps(out, indent=1))


ALT_SPREAD = ("Alternate Spread", "Alt Spread")
ALT_TOTAL = ("Alternate Total", "Alt Total")
TEAM_TOTAL = ("Team Total", "Alternate Team Total", "Alt Team Total")
FAMILY = {**{m: "alt_spread" for m in ALT_SPREAD}, **{m: "alt_total_normal_ref" for m in ALT_TOTAL},
          **{m: "team_total" for m in TEAM_TOTAL}}
ABBR = {"LAR": "LA", "WSH": "WAS", "JAC": "JAX"}
LABEL = {"NY Jets": "NYJ", "NY Giants": "NYG", "LA Chargers": "LAC", "LA Rams": "LA"}


def team_abbr(label):
    label = label.strip()
    return LABEL.get(label, ABBR.get(label.split()[0], label.split()[0]))


def imp(o):
    o = float(o); return 100 / (o + 100) if o > 0 else -o / (-o + 100)


def novig(o, u):
    a, b = imp(o), imp(u); return a / (a + b)


def odds_ok(v):
    try:
        x = float(v)
    except (TypeError, ValueError):
        return False
    return math.isfinite(x) and x == int(x) and abs(x) >= 100


def price_capture(M, rows):
    """Price every alt-spread / alt-total / team-total row of one capture from that game's own DK main lines.
    Returns (priced, refused): refused rows carry a named reason; nothing is dropped silently."""
    by = defaultdict(list)
    for r in rows:
        if " @ " in (r.get("game") or "") and not (r.get("player") or "").strip():
            by[r["game"]].append(r)
    priced, refused = [], []
    for game, rs in by.items():
        aw, hm = (team_abbr(x) for x in game.split(" @ "))
        mains = defaultdict(set)
        for r in rs:
            if r["market"] in ("Spread", "Total"):
                mains[r["market"]].add(r["line"])
        bad = [m for m in ("Spread", "Total") if len(mains[m]) != 1]
        for r in rs:
            fam = FAMILY.get(r["market"])
            if fam is None:
                continue
            why = None
            if bad:
                why = "NO_UNIQUE_MAIN_" + "_".join(bad).upper()
            elif not (odds_ok(r.get("over_price")) and odds_ok(r.get("under_price"))):
                why = "ONE_SIDED_OR_INVALID_PRICE"
            else:
                try:
                    line = float(r["line"])
                except (TypeError, ValueError):
                    why = "INVALID_LINE"
            if why:
                refused.append(dict(game=game, market=r["market"], line=r.get("line"), team=r.get("team"), reason=why)); continue
            h = float(next(iter(mains["Spread"]))); T = float(next(iter(mains["Total"]))); sm = -h
            push = None
            if fam == "alt_spread":
                p, push, bw = M.alt_spread(h, line); side = hm
            elif fam == "alt_total_normal_ref":
                p, bw, side = ref_p(T, SD_TOTAL_REF, line), None, "over"
            else:
                t = team_abbr(r.get("team") or "") if (r.get("team") or "").strip() else None
                if t not in (hm, aw):
                    refused.append(dict(game=game, market=r["market"], line=r["line"], team=r.get("team"), reason="TEAM_NOT_IN_GAME"))
                    continue
                it = (T + sm) / 2 if t == hm else (T - sm) / 2
                p, push, bw = M.team_total(it, line); side = t
            if p is None:
                refused.append(dict(game=game, market=r["market"], line=r["line"], team=r.get("team"), reason="NO_MODEL_TOO_FEW_NEIGHBOURS"))
                continue
            priced.append(dict(game=game, home=hm, away=aw, market=r["market"], family=fam, line=line, side=side,
                               main_home_spread=h, main_total=T, p_d1=p, p_push=push, bandwidth=bw,
                               p_market=novig(r["over_price"], r["under_price"]),
                               over_price=r["over_price"], under_price=r["under_price"],
                               capture_utc=r.get("capture_utc"), capture_time_ct=r.get("capture_time_ct")))
    return priced, refused


def espn_finals(paths):
    out = {}
    for p in paths:
        for e in json.load(open(p))["events"]:
            c = e["competitions"][0]
            if c["status"]["type"]["state"] != "post":
                continue
            sd = {x["homeAway"]: x for x in c["competitors"]}
            out[(team_abbr(sd["away"]["team"]["abbreviation"]), team_abbr(sd["home"]["team"]["abbreviation"]))] = (
                int(sd["home"]["score"]), int(sd["away"]["score"]))
    return out


def outcome(r, hp, ap):
    if r["family"] == "alt_spread":
        v = hp - ap + r["line"]; return None if v == 0 else float(v > 0)
    if r["family"] == "alt_total_normal_ref":
        v = hp + ap - r["line"]; return None if v == 0 else float(v > 0)
    pts = hp if r["side"] == r["home"] else ap
    return None if pts == r["line"] else float(pts > r["line"])


def score(rows, seed=20261212, reps=2000):
    if not rows:
        return dict(n=0)
    d = dict(n=len(rows), games=len({r["game"] for r in rows}),
             ll_d1=round(st.fmean(ll(r["p_d1"], r["y"]) for r in rows), 5),
             ll_market=round(st.fmean(ll(r["p_market"], r["y"]) for r in rows), 5),
             brier_d1=round(st.fmean((r["p_d1"] - r["y"]) ** 2 for r in rows), 5),
             brier_market=round(st.fmean((r["p_market"] - r["y"]) ** 2 for r in rows), 5),
             mean_abs_gap=round(st.fmean(abs(r["p_d1"] - r["p_market"]) for r in rows), 4))
    by = defaultdict(list)
    for r in rows:
        by[r["game"]].append(r)
    ks = sorted(by); rng = random.Random(seed); diffs = []
    for _ in range(reps):
        pool = [r for k in (rng.choice(ks) for _ in ks) for r in by[k]]
        diffs.append(st.fmean(ll(r["p_d1"], r["y"]) - ll(r["p_market"], r["y"]) for r in pool))
    diffs.sort(); d["ll_diff_95ci_game_clustered"] = [round(diffs[int(.025 * reps)], 5), round(diffs[int(.975 * reps) - 1], 5)]
    return d


def exploratory(a):
    M = Model(load_games(a.games, TRAIN)); fin = espn_finals(a.espn)
    rows, cen = [], defaultdict(int)
    for c in a.capture:
        pr, rf = price_capture(M, list(csv.DictReader(open(c, encoding="utf-8-sig"))))
        for x in rf:
            cen[x["reason"]] += 1
        for r in pr:
            f = fin.get((r["away"], r["home"]))
            if f is None:
                cen["NO_FINAL"] += 1; continue
            y = outcome(r, *f)
            if y is None:
                cen["PUSH"] += 1; continue
            rows.append(dict(r, y=y)); cen["GRADED"] += 1
    out = dict(status="EXPLORATORY_NOT_COUNTED_PAPER_0U", census=dict(cen),
               by_family={f: score([r for r in rows if r["family"] == f]) for f in sorted({r["family"] for r in rows})},
               two_tail_rows_note="alt rungs far from the main line carry near-certain prices; see by_band",
               by_band={b: score([r for r in rows if r["family"] != "alt_total_normal_ref" and lo <= r["p_market"] < hi])
                        for b, lo, hi in (("p_mkt<0.2", 0, .2), ("0.2-0.8", .2, .8), ("p_mkt>=0.8", .8, 1.01))})
    json.dump(out, open(a.out, "w"), indent=1); print(json.dumps(out, indent=1))


FREEZE_UTC = dt.datetime(2026, 12, 12, 18, 0, tzinfo=dt.timezone.utc)   # D1 freeze (PREREG_d1.md)
ET = ZoneInfo("America/New_York")


def sha256(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def aware(s):
    t = dt.datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    if t.tzinfo is None:
        raise ValueError("NAIVE_TIMESTAMP")
    return t.astimezone(dt.timezone.utc)


def kickoffs(games_csv, season):
    out = defaultdict(list)
    for r in csv.DictReader(open(games_csv)):
        if int(r["season"]) == season and r.get("gametime"):
            k = dt.datetime.fromisoformat(f"{r['gameday']}T{r['gametime']}").replace(tzinfo=ET).astimezone(dt.timezone.utc)
            out[(r["away_team"], r["home_team"])].append((r["game_id"], k))
    return out


CT = ZoneInfo("America/Chicago")


def row_capture_utc(r, capture_date):
    """capture_utc if the file has it (lines files); else capture_time_ct on the receipt's capture date (props
    files, same rule as the frozen N2 gate). Both present: they must agree to the minute."""
    ct = None
    if (r.get("capture_time_ct") or "").strip():
        hh, mm = r["capture_time_ct"].split()[0].split(":"); ap = r["capture_time_ct"].split()[1].upper()
        if ap not in ("AM", "PM"):
            raise ValueError("BAD_CAPTURE_TIME")
        d = dt.date.fromisoformat(capture_date)
        ct = dt.datetime(d.year, d.month, d.day, int(hh) % 12 + 12 * (ap == "PM"), int(mm), tzinfo=CT).astimezone(dt.timezone.utc)
    if (r.get("capture_utc") or "").strip():
        iso = aware(r["capture_utc"])
        if ct is not None and abs((iso - ct).total_seconds()) >= 60:
            raise ValueError("CONTRADICTORY_CAPTURE_TIMES")
        return iso
    if ct is None:
        raise ValueError("NO_CAPTURE_TIME")
    return ct


def forward(a, clock=lambda: dt.datetime.now(dt.timezone.utc)):
    """Shadow record for one receipted DK lines capture. clock is injectable for mechanics tests only."""
    receipt = json.loads(Path(a.receipt).read_text())
    if sha256(a.capture) != receipt.get("capture_file_sha256"):
        raise SystemExit("CAPTURE_SHA256_MISMATCH")
    if receipt.get("book") != "DraftKings" or receipt.get("source") != "dk_rendered_page":
        raise SystemExit("RECEIPT_NOT_DK_RENDERED")
    file_utc = aware(receipt["file_receipt_utc"])
    train = load_games(a.games, TRAIN)
    if TRAIN_FINGERPRINT and train_fingerprint(train) != TRAIN_FINGERPRINT:
        raise SystemExit("TRAIN_FINGERPRINT_MISMATCH")
    M = Model(train)
    rows = list(csv.DictReader(open(a.capture, encoding="utf-8-sig")))
    priced, refused = price_capture(M, rows)
    ko = kickoffs(a.games, int(receipt["capture_date"][:4]) - (int(receipt["capture_date"][5:7]) < 3))
    pred = clock(); recs = []
    for r in priced:
        why = []
        k = [x for x in ko.get((r["away"], r["home"]), []) if x[1] > FREEZE_UTC]
        if len(k) != 1:
            why.append("NO_UNIQUE_SCHEDULED_GAME")
        try:
            cu = row_capture_utc(r, receipt["capture_date"])
        except (TypeError, ValueError, KeyError, IndexError):
            cu = None; why.append("BAD_OR_MISSING_CAPTURE_UTC")
        if cu is not None:
            if not cu > FREEZE_UTC:
                why.append("CAPTURE_NOT_AFTER_FREEZE")
            if not cu <= file_utc:
                why.append("CAPTURE_AFTER_FILE_RECEIPT")
        if not file_utc < pred:
            why.append("PREDICTION_NOT_AFTER_RECEIPT")
        if len(k) == 1:
            r["game_id"], r["kickoff_utc"] = k[0][0], k[0][1].isoformat()
            if cu is not None and not cu < k[0][1]:
                why.append("CAPTURE_NOT_BEFORE_KICKOFF")
            if not pred < k[0][1]:
                why.append("PREDICTION_NOT_BEFORE_KICKOFF")
        r["reasons"] = why; r["status"] = "PRICED_SHADOW" if not why else "NOT_COUNTED"
        recs.append(r)
    cen = defaultdict(int)
    for r in recs:
        cen[r["status"]] += 1
        for w in r["reasons"]:
            cen[w] += 1
    for x in refused:
        cen["REFUSED:" + x["reason"]] += 1
    local = dict(status="PAPER_0U_SHADOW_NOT_ADOPTED", challenger="D1", prediction_utc=pred.isoformat(), receipt=receipt,
                 capture_sha256=sha256(a.capture), code_sha256=sha256(__file__), census=dict(cen), rows=recs, refused=refused)
    Path(a.out_local).write_text(json.dumps(local, indent=1) + "\n")
    pub = dict(local, local_record_sha256=sha256(a.out_local),
               rows=[{k: v for k, v in r.items() if k not in ("over_price", "under_price", "p_market")} for r in recs])
    Path(a.out_public).write_text(json.dumps(pub, indent=1) + "\n")
    print(json.dumps(dict(census=dict(cen)), indent=1))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    h = sub.add_parser("holdout"); h.add_argument("--games", required=True); h.add_argument("--out", required=True)
    e = sub.add_parser("exploratory"); e.add_argument("--games", required=True); e.add_argument("--out", required=True)
    e.add_argument("--capture", action="append", required=True); e.add_argument("--espn", action="append", required=True)
    w = sub.add_parser("forward")
    for k in ("--games", "--capture", "--receipt", "--out-local", "--out-public"):
        w.add_argument(k, required=True)
    a = ap.parse_args(argv)
    {"holdout": holdout, "exploratory": exploratory, "forward": forward}[a.cmd](a)


if __name__ == "__main__":
    main()
