"""v2.3 copy of the v2.2 prospective tool with DEFECT D15 fixed: before predicting DATE, completed games from
the day after the dataset's last day up to DATE-1 are fetched from ESPN and used for training (date boundary: day < DATE).
Prediction model is still FROZEN v2.2 (config hash asserted).
Original docstring: Prospective (forward-only) evaluation of FROZEN v2.2. PAPER / 0u / NON_COUNTED.
capture DATE : for games on DATE whose ESPN status is still 'pre' AND whose scheduled tip is after the capture time,
               record our own capture timestamp, the DraftKings (provider 100) line shown at capture ('current' block)
               and the frozen model's prediction. Lines captured this way are verifiably pregame (capture < tip).
grade        : join captured rows with ESPN finals and score model vs captured DraftKings line.
Training data: completed games in games_espn.jsonl (only games strictly before DATE are used)."""
import json, sys, os, hashlib, subprocess, urllib.request
from datetime import datetime, timezone, date, timedelta
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "cbb_challenger_v22"))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "cbb_calibration_audit"))
import challenger_v2 as c2, evaluate_v2 as ev, challenger_v22 as v, evaluate_v22 as e22

B = 'https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball'
C = 'https://sports.core.api.espn.com/v2/sports/basketball/leagues/mens-college-basketball'
EXPECTED_HASH = "2470fd1462a07c3eecef0084e0f71eb9b78d270d10da09cecca96911a9216ac6"


def get(u):
    return json.load(urllib.request.urlopen(urllib.request.Request(u, headers={'User-Agent': 'Mozilla/5.0'}), timeout=30))


def am(x):
    try: return float(str(x).replace('+', ''))
    except Exception: return None


def completed_from_scoreboard(sb, season_of):
    out = []
    for e_ in sb.get("events", []):
        comp = e_["competitions"][0]
        if not comp["status"]["type"].get("completed"):
            continue
        t = {x["homeAway"]: x for x in comp["competitors"]}
        if set(t) != {"home", "away"}:
            continue
        when = datetime.strptime(e_["date"], "%Y-%m-%dT%H:%MZ")
        d = (when - timedelta(hours=6)).date()
        ls = max(len(t["home"].get("linescores", [])), len(t["away"].get("linescores", [])))
        out.append(dict(id=e_["id"], utc=e_["date"], day=str(d), season=season_of(d), neutral=bool(comp.get("neutralSite")),
                        home=t["home"]["id"], away=t["away"]["id"], hs=int(t["home"]["score"]), as_=int(t["away"]["score"]),
                        periods=ls or 2, odds={}))
    return out


def training_rows(rows, day):
    """DATE BOUNDARY (D15): only games whose local (UTC-6) game day is strictly before the capture day."""
    return [r for r in rows if r["day"] < day]


def refresh(rows, day, fetch=None):
    """Append completed games for (last_day, day) exclusive from ESPN scoreboards; dedupe by id."""
    fetch = fetch or (lambda d: get(f"{B}/scoreboard?dates={d.replace('-', '')}&groups=50&limit=500"))
    have = {r["id"] for r in rows}
    last = max(r["day"] for r in rows)
    d = date.fromisoformat(last) + timedelta(days=1)
    end = date.fromisoformat(day)
    add = []
    season_of = lambda x: x.year + (1 if x.month >= 7 else 0)
    while d < end:
        for r in completed_from_scoreboard(fetch(d.isoformat()), season_of):
            if r["id"] not in have and r["day"] < day:
                add.append(r); have.add(r["id"])
        d += timedelta(days=1)
    return rows + add, add


def capture(day, games_path, out_dir):
    h, _ = e22.config_hash()
    assert h == EXPECTED_HASH, "v2.2 config changed after freeze"
    now = datetime.now(timezone.utc)
    sb = get(f"{B}/scoreboard?dates={day.replace('-', '')}&groups=50&limit=500")
    pend = []
    for ev_ in sb.get("events", []):
        comp = ev_["competitions"][0]
        tip = datetime.strptime(ev_["date"], "%Y-%m-%dT%H:%MZ").replace(tzinfo=timezone.utc)
        if comp["status"]["type"]["state"] != "pre" or tip <= now:
            continue
        t = {x["homeAway"]: x for x in comp["competitors"]}
        odds = get(f"{C}/events/{ev_['id']}/competitions/{ev_['id']}/odds")
        dk = [it for it in odds.get("items", []) if it["provider"]["id"] == "100"]
        line = None
        if dk:
            it = dk[0]; hc = it["homeTeamOdds"].get("current", {}); ac = it["awayTeamOdds"].get("current", {}); tc = it.get("current", {})
            line = dict(book="DraftKings", provider_id="100", spread_home=am(hc.get("pointSpread", {}).get("american")),
                        spread_home_price=am(hc.get("spread", {}).get("american")), spread_away_price=am(ac.get("spread", {}).get("american")),
                        ml_home=am(hc.get("moneyLine", {}).get("american")), ml_away=am(ac.get("moneyLine", {}).get("american")),
                        total=am(tc.get("total", {}).get("american")), over_price=am(tc.get("over", {}).get("american")),
                        under_price=am(tc.get("under", {}).get("american")))
        pend.append(dict(id=ev_["id"], utc=ev_["date"], tip_utc=ev_["date"], day=day, season=int(day[:4]) + (1 if int(day[5:7]) >= 7 else 0),
                         neutral=bool(comp.get("neutralSite")), home=t["home"]["id"], away=t["away"]["id"], hs=0, as_=0, periods=2,
                         pending=True, dk_at_capture=line))
    base = [json.loads(l) for l in open(games_path)]
    base, added = refresh(base, day)
    for r in base:
        r["d"] = date.fromisoformat(r["day"])
    base.sort(key=lambda r: (r["utc"], r["id"]))
    rows = [r for r in training_rows(base, day) if r["season"] in (2026, 2027)]
    print("refreshed completed games:", len(added))
    gp = {}
    for r in rows:
        for s in ("home", "away"):
            r[f"gp_{s}"] = gp.get((r["season"], r[s]), 0)
        for s in ("home", "away"):
            gp[(r["season"], r[s])] = gp.get((r["season"], r[s]), 0) + 1
    for p in pend:
        p["d"] = date.fromisoformat(day)
        for s in ("home", "away"):
            p[f"gp_{s}"] = gp.get((p["season"], p[s]), 0)
    allrows = rows + pend
    out = v.walk_forward(allrows, v.Cfg22(), {2026: date(2025, 11, 17), 2027: date(2026, 11, 10)})
    rc = v.recalibrated(out, v.Cfg22())
    sm = ev.rolling_sigma(rc); st = ev.rolling_sigma(rc, kind="total")
    ids = {p["id"] for p in pend}
    head = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, cwd=os.path.dirname(os.path.abspath(__file__))).stdout.strip()
    recs = []
    for g, hp, ap, md in rc:
        if g["id"] not in ids:
            continue
        m, t = hp - ap, hp + ap
        recs.append(dict(id=g["id"], tip_utc=g["tip_utc"], capture_utc=now.strftime("%Y-%m-%dT%H:%M:%SZ"), home=g["home"], away=g["away"],
                         neutral=g["neutral"], model_margin_home=m, model_total=t, sigma_margin=sm[g["id"]], sigma_total=st[g["id"]],
                         p_home_win=c2.win_prob(m, sm[g["id"]]), dk_at_capture=g["dk_at_capture"], config_sha256=h, git_head=head,
                         status="PAPER/0u/NON_COUNTED", train_data_last_day=max(r["day"] for r in rows)))
    os.makedirs(out_dir, exist_ok=True)
    path = f"{out_dir}/capture_{day}_{now.strftime('%Y%m%dT%H%M%SZ')}.jsonl"
    with open(path, "x") as f:
        for r in recs: f.write(json.dumps(r) + "\n")
    print(path, len(recs), hashlib.sha256(open(path, "rb").read()).hexdigest())


def grade_dates(rows):
    """D17: ESPN scoreboards are keyed by US (Eastern) date, so an evening tip such as 2026-12-03T03:30Z sits on the
    2026-12-02 board. Querying only the UTC tip date (as v2.2 grade did) silently drops every game tipping after
    00:00Z (6 PM CT). Query both the UTC date and the previous day; ids are unique so double hits are harmless."""
    out = set()
    for r in rows:
        t = datetime.strptime(r["tip_utc"], "%Y-%m-%dT%H:%MZ")
        out.add(t.date().isoformat())
        out.add((t - timedelta(days=1)).date().isoformat())
    return sorted(out)


def grade(capture_files, out):
    rows = []
    for f in capture_files:
        rows += [json.loads(l) for l in open(f)]
    finals = {}
    for d in grade_dates(rows):
        for dd in (d.replace("-", ""),):
            sb = get(f"{B}/scoreboard?dates={dd}&groups=50&limit=500")
            for e_ in sb.get("events", []):
                comp = e_["competitions"][0]
                if comp["status"]["type"].get("completed"):
                    t = {x["homeAway"]: x for x in comp["competitors"]}
                    finals[e_["id"]] = (int(t["home"]["score"]), int(t["away"]["score"]))
    G = [dict(r, final=finals[r["id"]]) for r in rows if r["id"] in finals]
    res = dict(n_captured=len(rows), n_graded=len(G))
    if G:
        am_ = np.array([g["final"][0] - g["final"][1] for g in G]); at = np.array([sum(g["final"]) for g in G])
        res["model_margin"] = c2.point_metrics([g["model_margin_home"] for g in G], am_)
        res["model_total"] = c2.point_metrics([g["model_total"] for g in G], at)
        y = [1.0 if a > 0 else 0.0 for a in am_]
        res["model_win"] = c2.prob_metrics([g["p_home_win"] for g in G], y)
        K = [(g, a, t_) for g, a, t_ in zip(G, am_, at) if g["dk_at_capture"] and g["dk_at_capture"]["spread_home"] is not None]
        if K:
            res["dk_margin"] = c2.point_metrics([-g["dk_at_capture"]["spread_home"] for g, _, _ in K], [a for _, a, _ in K])
            KT = [(g, t_) for g, _, t_ in K if g["dk_at_capture"]["total"] is not None]
            res["dk_total"] = c2.point_metrics([g["dk_at_capture"]["total"] for g, _ in KT], [t_ for _, t_ in KT])
            KM = [(g, a) for g, a, _ in K if g["dk_at_capture"]["ml_home"] and g["dk_at_capture"]["ml_away"] and a != 0]
            if KM:
                res["dk_novig_win"] = c2.prob_metrics([c2.novig(g["dk_at_capture"]["ml_home"], g["dk_at_capture"]["ml_away"]) for g, _ in KM], [1.0 if a > 0 else 0.0 for _, a in KM])
                res["model_win_same_games"] = c2.prob_metrics([g["p_home_win"] for g, _ in KM], [1.0 if a > 0 else 0.0 for _, a in KM])
    json.dump(res, open(out, "w"), indent=1)
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    if sys.argv[1] == "capture":
        capture(sys.argv[2], sys.argv[3], sys.argv[4])
    else:
        grade(sys.argv[3:], sys.argv[2])
