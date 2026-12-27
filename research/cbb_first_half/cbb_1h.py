"""CBB 1H challenger (C1H) pricer + grader against DraftKings 1H lines. PAPER / 0u / SHADOW (PREREG_cbb_1h.md).

Exploratory backtest (NOT counted): dates 20261205..20261211, no receipt filter.
Forward (counted, after the freeze): dates on/after 20261213, and only captures whose hash comment receipt was
posted before the cutoff (RECEIPT_LOG lines "name<TAB>comment_id<TAB>COMMENT_RECEIPT_BEFORE_CUTOFF").
The prediction is a deterministic function of the frozen constants and the receipted morning capture; no
post-capture input enters it.

1H expectations are anchored on DK's own full-game main lines from the same morning capture:
  mu_m1 = s_m * (home FG expected margin = -home spread),  mu_t1 = s_t * FG total,
  1H team = (mu_t1 +/- mu_m1) / 2.  Normal with continuity (whole lines push) and fitted TRAIN SDs.
Market = DK 1H two-sided price, multiplicative no-vig. Graded with ESPN half linescores.
Raw captures are local; only aggregates are printed.
A4 (proposed, prospective from GUARD_FROM): a morning capture refused by models/cbb/cbb_capture_sign_guard.py
(full-game Spread signed against the Moneyline favourite, or unreadable) is held whole under its census code.
A4 multiplicity (same dates): a repeated date, an identical repeated quote (book/market/team/line/prices) or an
identical repeated final event id counts once; conflicting duplicate quotes or finals are held, never first-wins.
Finals are checked for conflicts across the finals of every ADMITTED listed date (unique capture, receipt) before
grading; an unreadable finals file on a prospective date is reported as UNREADABLE_FINALS, never a crash. After grading, a prospective event
already graded on a pre-GUARD_FROM date is dropped (the original grade stands), and one graded on two prospective
dates is held on both (which capture was pregame is ambiguous). Quote identity: 1H Total ignores the team field;
prices compare as numbers.

  python3 -I cbb_1h.py FIT.json SCRATCH TORVIK_FORWARD_DIR OUT.json [YYYYMMDD,YYYYMMDD,...] [RECEIPT_LOG]
"""
import csv, glob, hashlib, json, math, random, statistics as st, sys
from collections import defaultdict
from pathlib import Path
sys.path.insert(0, sys.argv[3]); import forward as F  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from models.cbb import cbb_capture_sign_guard as SG  # noqa: E402
GUARD_FROM = "20261227"   # A4 is prospective: slates graded before this date keep their original grade

C = json.load(open(sys.argv[1])); S = sys.argv[2]
SM, STT = C["s_m"], C["s_t"]; SD = dict(m=C["train"]["sd_m1"], t=C["train"]["sd_t1"], tt=C["train"]["sd_tt1"])
Phi = lambda z: 0.5 * (1 + math.erf(z / math.sqrt(2)))


def p_over(mu, sd, line):
    if line == int(line):
        return 1 - Phi((line + 0.5 - mu) / sd), Phi((line + 0.5 - mu) / sd) - Phi((line - 0.5 - mu) / sd)
    return 1 - Phi((line - mu) / sd), 0.0


def imp(o):
    o = float(o); return 100 / (o + 100) if o > 0 else -o / (-o + 100)


def halves(path):
    return _halves(json.load(open(path)))


def _halves(doc):
    out = []
    for e in doc["events"]:
        c = e["competitions"][0]
        if not (c["status"]["type"]["state"] == "post" and c["status"]["type"].get("completed")):
            continue
        side = {x["homeAway"]: x for x in c["competitors"]}
        ls = {k: [float(l["value"]) for l in v.get("linescores", [])] for k, v in side.items()}
        if any(len(v) < 2 for v in ls.values()):
            continue
        names = lambda x: {F.norm(x["team"].get(k, "")) for k in ("location", "shortDisplayName", "displayName")} - {""}
        out.append(dict(id=e["id"], hn=names(side["home"]), an=names(side["away"]), h=ls["home"][0], a=ls["away"][0]))
    return out


DATES = sys.argv[5].split(",") if len(sys.argv) > 5 else [f"202612{d:02d}" for d in range(5, 12)]
OK = None
if len(sys.argv) > 6:
    OK = {ln.split("\t")[0] for ln in open(sys.argv[6]) if "\tCOMMENT_RECEIPT_BEFORE_CUTOFF" in ln}
# Standing pricing exclusions (amendment A1, before any counted row): Tennessee Volunteers; every college team
# located in Illinois (which also covers Hawai'i @ Northern Illinois).
EXCLUDED = {F.norm(x) for x in ("Tennessee", "Tennessee Volunteers", "Illinois", "Illinois Fighting Illini", "Illinois State",
            "Northern Illinois", "Southern Illinois", "SIU Edwardsville", "SIUE", "Eastern Illinois", "Western Illinois",
            "UIC", "Illinois Chicago", "Loyola Chicago", "Bradley", "DePaul", "Northwestern", "Chicago State")}
rows, cen = [], defaultdict(int)
seen_dates = set()


def admit(d):
    """(capture path, None) for an admitted date, else (None, census code). Receipt admission only; no finals read."""
    name = f"cbb_lines_{d}_morning.csv"
    mf = glob.glob(f"{S}/receipts/files/*/{name}")
    if not mf:
        return None, "NO_MORNING_CAPTURE"
    if len(mf) > 1:   # two receipts carry this file name: never let directory order pick one
        return None, "AMBIGUOUS_MORNING_CAPTURE"
    if OK is not None and name not in OK:
        return None, "NO_COMMENT_RECEIPT_BEFORE_CUTOFF"
    return mf[0], None


_FINALS, FINALS_SHA256 = {}, {}


def finals(d):
    """halves() of date d. On a prospective date the file is read ONCE (bytes hashed into FINALS_SHA256) and the same
    parse serves the preflight and grading; an unreadable file (not a regular readable file, or bad JSON) returns None."""
    path = f"{S}/espn/cbb_{d[:4]}-{d[4:6]}-{d[6:]}_final.json"
    if d < GUARD_FROM:
        return halves(path)
    if d not in _FINALS:
        try:
            with open(path, "rb") as fh:
                raw = fh.read()
            FINALS_SHA256[d] = hashlib.sha256(raw).hexdigest()
            _FINALS[d] = _halves(json.loads(raw))
        except FileNotFoundError as x:
            _FINALS[d] = x
        except (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError):
            _FINALS[d] = None
    if isinstance(_FINALS[d], FileNotFoundError):
        raise _FINALS[d]
    return _FINALS[d]


_sigs = defaultdict(set)   # A4 preflight: every final for an event id across the ADMITTED listed dates
for d in (dict.fromkeys(DATES) if max(DATES) >= GUARD_FROM else ()):   # pre-A4-only runs read nothing extra
    if admit(d)[0] is None:
        continue
    try:
        for e in finals(d) or ():
            _sigs[e["id"]].add((e["h"], e["a"], frozenset(e["hn"]), frozenset(e["an"])))
    except FileNotFoundError:
        pass
CONFLICT_IDS = {k for k, v in _sigs.items() if len(v) > 1}


def _px(o):
    try:
        return float(o)
    except ValueError:
        return o
for d in DATES:
    if d >= GUARD_FROM and d in seen_dates:
        cen["REPEATED_DATE"] += 1; continue
    seen_dates.add(d)
    name = f"cbb_lines_{d}_morning.csv"
    path, why = admit(d)
    if why:
        cen[why] += 1; continue
    mf = [path]
    g = defaultdict(dict); clash = set()
    cap = list(csv.DictReader(open(mf[0], encoding="utf-8-sig")))
    if d >= GUARD_FROM:
        try:
            SG.require_spread_sign_convention(cap, source=name)
        except SG.SpreadSignConventionMismatch as x:   # flipped or unreadable sign convention: hold, never price
            cen[str(x).split(":", 1)[0]] += 1; continue
    for r in cap:
        if (r.get("player") or "").strip() or " @ " not in r["game"]:
            continue
        aw, hm = (F.norm(x.strip()) for x in r["game"].split(" @ ", 1))
        m = r["market"].strip()
        try:
            line = float(r["line"])
        except ValueError:
            continue
        k = (hm, aw); team = F.norm(r.get("team") or "")
        if not team and m in ("Spread", "1H Spread"):   # A2: blank team = HOME line (DK capture convention)
            team = hm
        if (m == "Spread" and team == hm) or m == "Total":
            a = "fg_sp" if m == "Spread" else "fg_t"
            if g[k].setdefault(a, line) != line:   # two different full-game anchors: hold the game
                clash.add(k)
        elif m in ("1H Spread", "1H Total", "1H Team Total"):
            g[k].setdefault(m, []).append((team, line, r["over_price"], r["under_price"]))
    try:
        games = finals(d)
    except FileNotFoundError:
        cen["NO_ESPN_FINALS"] += 1; continue
    if games is None:
        cen["UNREADABLE_FINALS"] += 1; continue
    if d >= GUARD_FROM:   # A4: one final per event id; ids with conflicting finals in any listed file are held
        by_id = defaultdict(list)
        for e in games:
            by_id[e["id"]].append(e)
        games = []
        for eid, es in by_id.items():
            if eid in CONFLICT_IDS:
                cen["CONFLICTING_FINAL"] += len(es); continue
            if len(es) > 1:
                cen["DUPLICATE_EVENT"] += len(es) - 1
            games.append(es[0])
    for e in games:
        ks = [(x, y) for x in e["hn"] for y in e["an"] if (x, y) in g]
        if len(set(ks)) != 1:
            continue
        q = g[ks[0]]; hm, aw = ks[0]
        if (e["hn"] | e["an"]) & EXCLUDED:
            cen["OWNER_PRICING_EXCLUSION"] += 1; continue
        if ks[0] in clash:
            cen["CONFLICTING_FG_ANCHOR"] += 1; continue
        if "fg_sp" not in q or "fg_t" not in q:
            cen["NO_FG_ANCHOR"] += 1; continue
        mu_m = SM * (-q["fg_sp"]); mu_t = STT * q["fg_t"]
        for mk, quotes in q.items():
            if not mk.startswith("1H"):
                continue
            if d >= GUARD_FROM:   # A4: identical repeated quote counts once; conflicting prices hold the quote
                by_q = defaultdict(set)
                for t_, l_, po_, pu_ in quotes:
                    by_q[("" if mk == "1H Total" else t_, l_)].add((_px(po_), _px(pu_)))
                n_q = defaultdict(int)
                for t_, l_, _, _ in quotes:
                    n_q[("" if mk == "1H Total" else t_, l_)] += 1
                kept = []
                for qk, prices in by_q.items():
                    if len(prices) > 1:
                        cen["CONFLICTING_QUOTE"] += n_q[qk]; continue
                    if n_q[qk] > 1:
                        cen["DUPLICATE_QUOTE"] += n_q[qk] - 1
                    kept.append((*qk, *(str(x) for x in next(iter(prices)))))
                quotes = kept
            for team, line, po, pu in quotes:
                try:
                    a, b = imp(po), imp(pu)
                except ValueError:
                    cen["ONE_SIDED"] += 1; continue
                pm = a / (a + b)
                if mk == "1H Total":
                    p, push = p_over(mu_t, SD["t"], line); y = e["h"] + e["a"]; won = y > line
                elif mk == "1H Spread":      # listed team covers: team margin + line > 0
                    sgn = 1 if team == hm else -1 if team == aw else 0
                    if not sgn:
                        cen["SPREAD_TEAM_UNMATCHED"] += 1; continue
                    p, push = p_over(-sgn * mu_m, SD["m"], line)    # P(-team_margin < line) = P(cover)
                    p = 1 - p - push
                    y = sgn * (e["h"] - e["a"]) + line; won = y > 0
                    if y == 0:
                        cen["PUSH"] += 1; continue
                else:
                    sgn = 1 if team == hm else -1 if team == aw else 0
                    if not sgn:
                        cen["TT_TEAM_UNMATCHED"] += 1; continue
                    mu = (mu_t + sgn * mu_m) / 2; p, push = p_over(mu, SD["tt"], line)
                    y = e["h"] if sgn == 1 else e["a"]; won = y > line
                if mk != "1H Spread" and y == line:
                    cen["PUSH"] += 1; continue
                p = p / (1 - push) if push < 1 else p
                rows.append(dict(game=f"{d}:{e['id']}", eid=e["id"], d=d, mk=mk, p=min(max(p, 1e-4), 1 - 1e-4), pm=pm, y=float(won)))
                cen["GRADED"] += 1

# A4 post-filter (order-independent): judge each prospective event by every date on which it was actually graded.
_pre = {r["eid"] for r in rows if r["d"] < GUARD_FROM}
_dates = defaultdict(set)
for r in rows:
    if r["d"] >= GUARD_FROM:
        _dates[r["eid"]].add(r["d"])
_drop = set()
for eid, ds in _dates.items():
    if eid in _pre:
        cen["DUPLICATE_EVENT"] += len(ds); _drop.add(eid)
    elif len(ds) > 1:
        cen["EVENT_ON_MULTIPLE_DATES"] += 1; _drop.add(eid)
if _drop:
    kept_rows = [r for r in rows if not (r["d"] >= GUARD_FROM and r["eid"] in _drop)]
    cen["GRADED"] -= len(rows) - len(kept_rows); rows = kept_rows
    if not cen["GRADED"]:
        del cen["GRADED"]


def ll(p, y): return -(y * math.log(p) + (1 - y) * math.log(1 - p))


def agg(rs):
    if not rs:
        return dict(n=0, games=0)
    return dict(n=len(rs), games=len({r["game"] for r in rs}), ll_model=round(st.fmean(ll(r["p"], r["y"]) for r in rs), 4),
                ll_market=round(st.fmean(ll(r["pm"], r["y"]) for r in rs), 4),
                brier_model=round(st.fmean((r["p"] - r["y"]) ** 2 for r in rs), 4),
                brier_market=round(st.fmean((r["pm"] - r["y"]) ** 2 for r in rs), 4),
                mean_abs_p_minus_market=round(st.fmean(abs(r["p"] - r["pm"]) for r in rs), 4))


def boot(rs, reps=2000, seed=20261212):
    if not rs:
        return None
    by = defaultdict(list)
    for r in rs:
        by[r["game"]].append(r)
    ks = sorted(by); rng = random.Random(seed); d = []
    for _ in range(reps):
        pool = [r for k in (rng.choice(ks) for _ in ks) for r in by[k]]
        d.append(st.fmean(ll(r["p"], r["y"]) - ll(r["pm"], r["y"]) for r in pool))
    d.sort(); return [round(d[int(0.025 * reps)], 4), round(d[int(0.975 * reps) - 1], 4)]


out = dict(status="EXPLORATORY_NOT_COUNTED_PAPER_0U" if OK is None else "FORWARD_SHADOW_PAPER_0U", dates=DATES, constants=dict(s_m=SM, s_t=STT, **{f"sd_{k}": v for k, v in SD.items()}),
           census=dict(cen), **({"finals_sha256": FINALS_SHA256} if FINALS_SHA256 else {}), all=agg(rows), ll_diff_model_minus_market_95ci=boot(rows),
           by_market={m: agg([r for r in rows if r["mk"] == m]) for m in sorted({r["mk"] for r in rows})})
json.dump(out, open(sys.argv[4], "w"), indent=1); print(json.dumps(out, indent=1))
