"""Forward retest of CBB pace shrinkage (k=3) on the operative Torvik -> CBB-model pipeline.

PAPER / 0u / NON_COUNTED. Follows research/torvik_pace_forward/PREREGISTRATION.md exactly.
Subcommands:
  snapshot --out DIR                      fetch Torvik 2027 team_results.csv + ESPN slate; write bytes + receipt
  grade --snapshot CSV --receipt JSON --morning DK_CSV --espn ESPN_JSON --out JSON
  summary RESULT_JSON...                  pooled paired bootstrap per the prereg (needs >= 5 dates)
Frozen model code is imported read-only; nothing here edits it.
"""
import argparse, csv, hashlib, io, json, random, re, sys, urllib.request
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from statistics import mean

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "engine"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(ROOT / "research" / "go_20261205"))
from sportsedge_v5 import devig_power, implied, payout  # noqa: E402 (frozen, read-only)
import operative as O  # noqa: E402 (consumer r1 + frozen v5, read-only)
from cbb_pace_shrinkage import norm as _base_norm  # noqa: E402

LOCAL_ALIASES = {"connecticut": "uconn", "grambling state": "grambling", "sam houston state": "sam houston",
                 "cal baptist": "california baptist", "louisiana monroe": "ul monroe", "ulm": "ul monroe",
                 "tennessee martin": "ut martin", "md eastern shore": "maryland eastern shore",
                 "csu bakersfield": "cal state bakersfield", "csun": "cal state northridge",
                 "queens university": "queens", "loyola maryland": "loyola md"}


def norm(s):
    """GO-backtest norm plus: drop a leading AP rank ("13 Duke"), mid-name St. = Saint, Torvik spellings."""
    s = re.sub(r"^\s*\d{1,2}\s+", "", s or "")
    s = _base_norm(s)
    s = re.sub(r"^cal st ", "cal state ", s)
    s = re.sub(r"(?<=\w) st (?=\w)", " saint ", s)
    return LOCAL_ALIASES.get(s, s)

K, LEAGUE_T = O.K, O.LEAGUE_T
TORVIK_URL = "https://barttorvik.com/2027_team_results.csv"
ESPN_URL = ("https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball/scoreboard"
            "?dates={d}&groups=50&limit=500")
SEED, REPS = 20261205, 2000


def _get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "SportsEdge-research/1.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read(), dict(r.headers)


def snapshot(out, date_ct):
    out = Path(out); out.mkdir(parents=True, exist_ok=True)
    ebody, _ = _get(ESPN_URL.format(d=date_ct.replace("-", "")))
    tips = [e["date"] for e in json.loads(ebody)["events"]]
    body, hdr = _get(TORVIK_URL)
    fetched = datetime.now(timezone.utc)
    first_tip = min(tips) if tips else None
    stamp = fetched.strftime("%Y%m%dT%H%M%SZ")
    (out / f"torvik_2027_team_results_{stamp}.csv").write_bytes(body)
    (out / f"espn_slate_{date_ct}_{stamp}.json").write_bytes(ebody)
    tip_dt = datetime.fromisoformat(first_tip.replace("Z", "+00:00")) if first_tip else None
    rec = dict(url=TORVIK_URL, fetched_utc=fetched.isoformat(), sha256=hashlib.sha256(body).hexdigest(),
               bytes=len(body), last_modified=hdr.get("Last-Modified") or hdr.get("last-modified"),
               slate_date_ct=date_ct, first_tip_utc=first_tip, n_slate_games=len(tips),
               pre_tip=bool(tip_dt and fetched < tip_dt))
    (out / f"torvik_receipt_{date_ct}_{stamp}.json").write_text(json.dumps(rec, indent=1) + "\n")
    return rec


def load_torvik(path):
    raw = Path(path).read_text(encoding="utf-8-sig")
    teams = {}
    for r in csv.DictReader(io.StringIO(raw)):
        w, l = (int(x) for x in r["record"].split("-")[:2])
        t = {"team": r["team"], "games": float(w + l), "adjoe": float(r["adjoe"]),
             "adjde": float(r["adjde"]), "adj_t": float(r["adjt"])}
        teams[norm(r["team"])] = t
    return teams


def shrunk(t):
    s = dict(t)
    s["adj_t"] = O.tempo(t, True)
    return s


def dk_totals(path):
    out = {}
    for r in csv.DictReader(open(path, encoding="utf-8-sig")):
        if r["market"].strip().lower() != "total" or r["player"] or r["team"] or " @ " not in r["game"]:
            continue
        try:
            line, o, u = float(r["line"]), float(r["over_price"]), float(r["under_price"])
        except ValueError:
            continue
        away, home = (x.strip() for x in r["game"].split(" @ ", 1))
        out.setdefault((norm(home), norm(away)), dict(line=line, over=o, under=u))
    return out


def espn_games(path):
    games = []
    for e in json.loads(Path(path).read_text())["events"]:
        c = e["competitions"][0]
        side = {x["homeAway"]: x for x in c["competitors"]}
        names = lambda x: {norm(x["team"].get(k, "")) for k in ("location", "shortDisplayName", "displayName")} - {""}
        final = c["status"]["type"]["state"] == "post" and c["status"]["type"].get("completed")
        games.append(dict(id=e["id"], tip=e["date"], neutral=bool(c.get("neutralSite")),
                          hn=names(side["home"]), an=names(side["away"]),
                          hpts=float(side["home"]["score"]) if final else None,
                          apts=float(side["away"]["score"]) if final else None, final=bool(final)))
    return games


def _pick(cands, keys):
    """Unique Torvik team for an ESPN name set; None if absent. T1: names hitting two different teams -> 'AMBIGUOUS'
    (never resolved by set iteration order, which is randomized per process)."""
    hits = {cands[k]["team"]: cands[k] for k in sorted(keys) if k in cands}
    return None if not hits else next(iter(hits.values())) if len(hits) == 1 else "AMBIGUOUS"


def grade(snapshot_csv, receipt, morning, espn_json):
    rec = json.loads(Path(receipt).read_text())
    teams = load_torvik(snapshot_csv)
    if hashlib.sha256(Path(snapshot_csv).read_bytes()).hexdigest() != rec["sha256"]:
        raise SystemExit("SNAPSHOT_HASH_MISMATCH")
    mkt = dk_totals(morning)
    lg_off = O.league_off(teams)
    rows, reasons = [], defaultdict(int)
    for g in espn_games(espn_json):
        if not rec["pre_tip"]:
            reasons["SNAPSHOT_AFTER_TIP"] += 1; continue
        h, a = _pick(teams, g["hn"]), _pick(teams, g["an"])
        if "AMBIGUOUS" in (h, a):
            reasons["TEAM_NAME_AMBIGUOUS"] += 1; continue
        if h is None or a is None:
            reasons["TEAM_NOT_IN_TORVIK"] += 1; continue
        ms = {json.dumps(mkt[(x, y)], sort_keys=True) for x in sorted(g["hn"]) for y in sorted(g["an"]) if (x, y) in mkt}
        if len(ms) > 1:
            reasons["DK_TOTAL_AMBIGUOUS"] += 1; continue
        m = json.loads(ms.pop()) if ms else None
        if m is None:
            reasons["NO_DK_TOTAL"] += 1; continue
        if not g["final"]:
            reasons["NOT_FINAL"] += 1; continue
        actual = g["hpts"] + g["apts"]
        if actual == m["line"]:
            reasons["PUSH"] += 1; continue
        y = 1.0 if actual > m["line"] else 0.0
        out = dict(espn_id=g["id"], home=h["team"], away=a["team"], line=m["line"], over=m["over"],
                   under=m["under"], actual=actual, y=y)
        for arm, shrink in (("A", False), ("B", True)):
            hp, ap = O.project(h, a, lg_off, g["neutral"], shrink)
            out[f"proj_{arm}"] = round(hp + ap, 3)
            out[f"p_{arm}"] = O.prob(h["team"], a["team"], hp, ap, "TOTAL", m["line"])
        out["p_M"], _ = devig_power(implied(m["over"]), implied(m["under"]))
        rows.append(out)
    return dict(status="RESEARCH_ONLY_PAPER_0U_NON_COUNTED", slate_date_ct=rec["slate_date_ct"],
                receipt=rec, morning_sha256=hashlib.sha256(Path(morning).read_bytes()).hexdigest(),
                espn_sha256=hashlib.sha256(Path(espn_json).read_bytes()).hexdigest(),
                n_graded=len(rows), excluded=dict(reasons), rows=rows)


def _boot(by_date, f):
    dates = sorted(by_date)
    rng = random.Random(SEED)
    stats = []
    for _ in range(REPS):
        pool = [r for d in (rng.choice(dates) for _ in dates) for r in by_date[d]]
        stats.append(f(pool))
    stats.sort()
    return [round(stats[int(0.025 * REPS)], 5), round(stats[int(0.975 * REPS) - 1], 5)]


def summary(paths):
    by_date = {}
    for p in paths:
        d = json.loads(Path(p).read_text())
        by_date[d["slate_date_ct"]] = d["rows"]
    rows = [r for v in by_date.values() for r in v]
    br = lambda pool, k: mean((r[k] - r["y"]) ** 2 for r in pool)
    res = dict(dates=len(by_date), n=len(rows),
               brier={k: round(br(rows, f"p_{k}"), 5) for k in "ABM"} if rows else None,
               mae={k: round(mean(abs(r[f"proj_{k}"] - r["actual"]) for r in rows), 3) for k in "AB"} if rows else None)
    if len(by_date) >= 5 and rows:
        res["B_minus_A_ci95"] = _boot(by_date, lambda pl: br(pl, "p_B") - br(pl, "p_A"))
        res["B_minus_M_ci95"] = _boot(by_date, lambda pl: br(pl, "p_B") - br(pl, "p_M"))
    else:
        res["inference"] = "WITHHELD_FEWER_THAN_5_DATES"
    res["checkpoint_1_reached"] = len(by_date) >= 20 and len(rows) >= 300
    return res


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("snapshot"); s.add_argument("--out", required=True); s.add_argument("--date-ct", required=True)
    g = sub.add_parser("grade")
    for k in ("snapshot", "receipt", "morning", "espn", "out"):
        g.add_argument("--" + k, required=True)
    m = sub.add_parser("summary"); m.add_argument("results", nargs="+")
    a = ap.parse_args()
    if a.cmd == "snapshot":
        print(json.dumps(snapshot(a.out, a.date_ct), indent=1))
    elif a.cmd == "grade":
        r = grade(a.snapshot, a.receipt, a.morning, a.espn)
        Path(a.out).write_text(json.dumps(r, indent=1) + "\n")
        print(json.dumps({k: r[k] for k in ("slate_date_ct", "n_graded", "excluded")}))
    else:
        print(json.dumps(summary(a.results), indent=1))
