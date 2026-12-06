"""NFL paper leans for every captured DK market (owner go, #57 / main chat 2026-12-06). PAPER / 0u / NON_COUNTED.

Every captured row gets the DK no-vig probability (power de-vig) and EITHER a frozen-model lean OR an explicit
status (NO_MODEL / NO_MATCH / ...). Nothing is left blank. Models here are deliberately simple and frozen at the
commit that adds params JSON; they are NOT the N2 test (N2 owns Receptions / Receiving / Rushing / Passing Yards and is
untouched; those rows are labelled N2_MARKET here and get no second lean).

Models (all point-in-time: only weeks < the game's week of the same season, plus earlier seasons for priors):
  ATD      Poisson: lambda = shrunk rate of (rush+rec) TDs per game over the last <= 8 games; P(>=1).
  PASS_TD  Poisson on passing TDs (same shrinkage form, QB prior).
  ATT/CMP  Normal: shrunk trailing mean (last <= 8), residual SD fitted on TRAIN.
  RR       Normal on rush+rec yards: shrunk trailing mean, SD = a + b*mean fitted on TRAIN.
  GAME     Ridge ratings from this season's results: margin = HFA + r_home - r_away; points = mu + off - def.
           Spread/ML/Total/Team total via Normal with SDs fitted on TRAIN (walk-forward, weeks >= 3).
TRAIN seasons 2018-2022; DEV 2023-2025 is descriptive only. Fitted constants live in params JSON (frozen).
"""
import argparse, csv, hashlib, json, math, re, sys, unicodedata
from collections import defaultdict
from datetime import datetime, timezone

TRAIN = range(2018, 2023)
DEV = range(2023, 2026)
LAG = 8
N2_MARKETS = {"Passing Yards", "Receiving Yards", "Receptions", "Rushing Yards"}
PROP_MODEL = {"Anytime TD": "ATD", "Passing TDs": "PASS_TD", "Pass Attempts": "ATT", "Completions": "CMP",
              "Rush + Rec Yards": "RR"}
GAME_MODEL = {"Spread", "Moneyline", "Total", "Team Total"}


def f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return 0.0


def norm(name):
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[.'\-]", "", s)
    s = re.sub(r"\b(jr|sr|ii|iii|iv|v)\b", "", s)
    return re.sub(r"\s+", " ", s).strip()


def phi(z):
    return 0.5 * (1 + math.erf(z / math.sqrt(2)))


def pois_ge(lam, k):
    """P(X >= k) for Poisson(lam)."""
    return 1 - sum(math.exp(-lam) * lam ** i / math.factorial(i) for i in range(k))


# ----------------------------------------------------------------------------------------------- data
def load_stats(paths):
    """player-week rows (REG only) -> list of dicts with the fields used."""
    out = []
    for p in paths:
        with open(p, newline="") as fh:
            for r in csv.DictReader(fh):
                if r["season_type"] != "REG":
                    continue
                out.append(dict(pid=r["player_id"], name=r.get("player_display_name") or r["player_name"],
                                pos=r["position"], season=int(r["season"]), week=int(r["week"]), team=r["team"],
                                td=f(r["rushing_tds"]) + f(r["receiving_tds"]), ptd=f(r["passing_tds"]),
                                att=f(r["attempts"]), cmp=f(r["completions"]),
                                rr=f(r["rushing_yards"]) + f(r["receiving_yards"])))
    return out


def history(stats):
    h = defaultdict(list)
    for r in stats:
        h[r["pid"]].append(r)
    for v in h.values():
        v.sort(key=lambda r: (r["season"], r["week"]))
    return h


def prior_games(hist, season, week):
    """Games strictly before (season, week); the last LAG of them (any season)."""
    g = [r for r in hist if (r["season"], r["week"]) < (season, week)]
    return g[-LAG:]


def load_games(path):
    out = []
    with open(path, newline="") as fh:
        for r in csv.DictReader(fh):
            if r["game_type"] == "REG":
                out.append(r)
    return out


# ----------------------------------------------------------------------------------------------- prop models
STAT = {"ATD": "td", "PASS_TD": "ptd", "ATT": "att", "CMP": "cmp", "RR": "rr"}
POSITIONS = {"ATD": ("RB", "WR", "TE", "QB"), "PASS_TD": ("QB",), "ATT": ("QB",), "CMP": ("QB",),
             "RR": ("RB", "WR", "TE", "QB")}


def shrunk_mean(prior, stat, k, prior_mean):
    n = len(prior)
    s = sum(r[stat] for r in prior)
    return (s + k * prior_mean) / (n + k)


def prop_prob(model, P, prior, pos, line):
    """P(over) for the prop. ATD: P(>=1 TD). Returns None when not priceable."""
    if model not in P or len(prior) < 3:
        return None
    m = P[model]
    pm = m["prior_mean"].get(pos)
    if pm is None:
        return None
    mu = shrunk_mean(prior, STAT[model], m["k"], pm)
    if model == "ATD":
        return pois_ge(mu, 1)
    if model == "PASS_TD":
        return pois_ge(mu, int(math.floor(line)) + 1)
    sd = m["sd_a"] + m["sd_b"] * mu
    return 1 - phi((line - mu) / max(sd, 1e-6))


def fit_props(stats):
    """Grid-fit k, position prior means and SD on TRAIN player-games with >= 3 prior games."""
    h = history(stats)
    P = {}
    for model, stat in STAT.items():
        pos_ok = POSITIONS[model]
        rows = []
        for pid, g in h.items():
            for i, r in enumerate(g):
                if r["season"] not in TRAIN or r["pos"] not in pos_ok:
                    continue
                pr = g[max(0, i - LAG):i]
                if len(pr) >= 3:
                    rows.append((r, pr))
        prior_mean = {}
        for pos in pos_ok:
            xs = [r[stat] for r, _ in rows if r["pos"] == pos]
            if xs:
                prior_mean[pos] = sum(xs) / len(xs)
        best = None
        for k in (0.5, 1, 2, 3, 4, 6, 8, 12):
            mus = [(shrunk_mean(pr, stat, k, prior_mean[r["pos"]]), r[stat]) for r, pr in rows]
            if model in ("ATD", "PASS_TD"):
                ll = -sum((y * math.log(max(mu, 1e-9)) - mu) for mu, y in mus) / len(mus)   # Poisson deviance part
            else:
                ll = sum((y - mu) ** 2 for mu, y in mus) / len(mus)
            if best is None or ll < best[0]:
                best = (ll, k, mus)
        _, k, mus = best
        sd_a, sd_b = 0.0, 0.0
        if model not in ("ATD", "PASS_TD"):
            # |residual| * sqrt(pi/2) ~ SD; regress on mu
            xs = [mu for mu, _ in mus]
            ys = [abs(y - mu) * math.sqrt(math.pi / 2) for mu, y in mus]
            mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
            sxx = sum((x - mx) ** 2 for x in xs)
            sd_b = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx if sxx else 0.0
            sd_a = my - sd_b * mx
            if model in ("ATT", "CMP"):          # QB volume: constant SD is the frozen form
                sd_a, sd_b = my, 0.0
        P[model] = dict(k=k, prior_mean={p: round(v, 5) for p, v in prior_mean.items()},
                        sd_a=round(sd_a, 4), sd_b=round(sd_b, 5), n_train=len(rows), fit_loss=round(best[0], 5))
    return P


# ----------------------------------------------------------------------------------------------- game model
def ridge_ratings(games, season, week, lam):
    """This season's completed games before `week` -> (r, off, deff, hfa, mu). Simple ridge via Gauss-Seidel."""
    gs = [g for g in games if int(g["season"]) == season and int(g["week"]) < week and g["result"] != ""]
    teams = sorted({g["home_team"] for g in gs} | {g["away_team"] for g in gs})
    r = {t: 0.0 for t in teams}; off = dict(r); de = dict(r)
    if not gs:
        return r, off, de, 1.5, 22.0
    neutral = lambda g: g["location"] == "Neutral"
    hfa, mu = 1.5, sum(f(g["home_score"]) + f(g["away_score"]) for g in gs) / (2 * len(gs))
    for _ in range(30):
        for t in teams:
            num = den = 0.0
            for g in gs:
                h, a = g["home_team"], g["away_team"]
                ha = 0.0 if neutral(g) else hfa
                m = f(g["result"])
                if t == h:
                    num += m - ha + r[a]; den += 1
                elif t == a:
                    num += -m + ha + r[h]; den += 1
            r[t] = num / (den + lam)
        nh = [g for g in gs if not neutral(g)]
        if nh:
            hfa = sum(f(g["result"]) - r[g["home_team"]] + r[g["away_team"]] for g in nh) / (len(nh) + lam)
        for t in teams:
            n1 = d1 = n2 = d2 = 0.0
            for g in gs:
                for me, op, pts in ((g["home_team"], g["away_team"], f(g["home_score"])),
                                    (g["away_team"], g["home_team"], f(g["away_score"]))):
                    if me == t:
                        n1 += pts - mu + de[op]; d1 += 1
                    if op == t:
                        n2 += mu + off[me] - pts; d2 += 1
            off[t] = n1 / (d1 + lam); de[t] = n2 / (d2 + lam)
    return r, off, de, hfa, mu


def game_pred(R, home, away, neutral):
    r, off, de, hfa, mu = R
    ha = 0.0 if neutral else hfa
    margin = ha + r.get(home, 0.0) - r.get(away, 0.0)
    hp = mu + off.get(home, 0.0) - de.get(away, 0.0) + ha / 2
    ap = mu + off.get(away, 0.0) - de.get(home, 0.0) - ha / 2
    return margin, hp, ap


def fit_game(games):
    """Walk-forward on TRAIN, weeks >= 3: choose ridge lambda by margin MSE; fit SDs of margin, total, team pts."""
    best = None
    for lam in (2, 4, 8, 16, 32, 64):
        res = []
        for season in TRAIN:
            for week in range(3, 19):
                wk = [g for g in games if int(g["season"]) == season and int(g["week"]) == week and g["result"] != ""]
                if not wk:
                    continue
                R = ridge_ratings(games, season, week, lam)
                for g in wk:
                    m, hp, ap = game_pred(R, g["home_team"], g["away_team"], g["location"] == "Neutral")
                    res.append((f(g["result"]) - m, f(g["total"]) - hp - ap,
                                f(g["home_score"]) - hp, f(g["away_score"]) - ap))
        mse = sum(x[0] ** 2 for x in res) / len(res)
        if best is None or mse < best[0]:
            best = (mse, lam, res)
    mse, lam, res = best
    sd = lambda i: math.sqrt(sum(x[i] ** 2 for x in res) / len(res))
    tt = math.sqrt(sum(x[2] ** 2 + x[3] ** 2 for x in res) / (2 * len(res)))
    return dict(lam=lam, sd_margin=round(sd(0), 3), sd_total=round(sd(1), 3), sd_team=round(tt, 3), n_train=len(res))


# ----------------------------------------------------------------------------------------------- de-vig
def implied(a):
    a = float(a)
    return 100 / (a + 100) if a > 0 else -a / (-a + 100)


def devig_power(p1, p2):
    lo, hi = 0.5, 20.0
    for _ in range(100):
        k = (lo + hi) / 2
        lo, hi = (k, hi) if p1 ** k + p2 ** k > 1 else (lo, k)
    return p1 ** k


# ----------------------------------------------------------------------------------------------- record
TEAM_FIX = {"LAR": "LA", "JAC": "JAX", "WSH": "WAS", "LVR": "LV", "OAK": "LV"}


TWO_WORD = {"LA CHARGERS": "LAC", "LA RAMS": "LA", "NY GIANTS": "NYG", "NY JETS": "NYJ"}


def abbr(token):
    """Capture team text ('LA Chargers', 'KC Chiefs' or a bare abbreviation) -> nflverse abbreviation."""
    up = token.strip().upper()
    for k, v in TWO_WORD.items():
        if up.startswith(k):
            return v
    t = up.split(" ")[0]
    return TEAM_FIX.get(t, t)


def record(capture, stats, games, params, season, week, as_of):
    h = history(stats)
    by_name = defaultdict(set)
    last_team = {}
    for pid, g in h.items():
        cur = [r for r in g if (r["season"], r["week"]) < (season, week)]
        if not cur:
            continue
        last_team[pid] = cur[-1]["team"]
        by_name[norm(cur[-1]["name"])].add(pid)
    Rcache = {}
    out, census = [], defaultdict(int)
    with open(capture, newline="") as fh:
        rows = list(csv.DictReader(fh))
    for i, x in enumerate(rows):
        mk = x["market"]
        rec = dict(row=i + 2, game=x["game"], market=mk, player=x["player"], team=x["team"], line=x["line"])
        try:
            po, pu = implied(x["over_price"]), implied(x["under_price"])
            p_mkt = devig_power(po, pu)
            two = True
        except (ValueError, ZeroDivisionError, TypeError):
            p_mkt, two = None, False
        p_raw_one_sided = None
        if p_mkt is None:
            try:
                p_raw_one_sided = implied(x["over_price"])        # one-sided (e.g. ATD yes only): vig INCLUDED
            except (ValueError, ZeroDivisionError, TypeError):
                pass
        rec["dk_novig_p_over"] = round(p_mkt, 5) if p_mkt is not None else None
        rec["dk_raw_p_over_one_sided"] = round(p_raw_one_sided, 5) if p_raw_one_sided is not None else None
        p, status = None, None
        if mk in N2_MARKETS:
            status = "N2_MARKET_SEE_N2_RECORD"
        elif mk in PROP_MODEL and x["player"].endswith("D/ST"):
            status = "NO_MODEL_DST"
        elif mk in PROP_MODEL:
            model = PROP_MODEL[mk]
            cands = [pid for pid in by_name.get(norm(x["player"]), set()) if last_team.get(pid) == abbr(x["team"])]
            if len(cands) != 1:
                status = "NO_MATCH_PLAYER" if not cands else "AMBIGUOUS_PLAYER"
            else:
                g = h[cands[0]]
                prior = prior_games(g, season, week)
                pos = g[-1]["pos"]
                if mk != "Anytime TD" and x["line"] == "":
                    status = "NO_LINE"
                else:
                    p = prop_prob(model, params["props"], prior, pos, f(x["line"]))
                    status = model if p is not None else "NOT_PRICEABLE_FEWER_THAN_3_GAMES_OR_POSITION"
        elif mk in GAME_MODEL:
            away_t, home_t = (abbr(s) for s in x["game"].split(" @ "))
            gm = next((g for g in games if int(g["season"]) == season and int(g["week"]) == week
                       and g["home_team"] == home_t and g["away_team"] == away_t), None)
            if gm is None:
                status = "NO_SCHEDULE_MATCH"
            else:
                key = (season, week)
                if key not in Rcache:
                    Rcache[key] = ridge_ratings(games, season, week, params["game"]["lam"])
                m, hp, ap = game_pred(Rcache[key], home_t, away_t, gm["location"] == "Neutral")
                G = params["game"]
                if mk == "Spread":           # capture convention: line = HOME spread, over_price = HOME
                    p = phi((m + f(x["line"])) / G["sd_margin"])
                elif mk == "Moneyline":
                    p = phi(m / G["sd_margin"])
                elif mk == "Total":
                    p = 1 - phi((f(x["line"]) - hp - ap) / G["sd_total"])
                else:
                    t = abbr(x["team"])
                    if t not in (home_t, away_t):          # bare 'NY' / 'LA': resolve only if one side matches
                        sides = [ab for txt, ab in zip(x["game"].split(" @ "), (away_t, home_t))
                                 if txt.strip().split(" ")[0].upper() == x["team"].strip().upper()]
                        t = sides[0] if len(sides) == 1 else t
                    pts = hp if t == home_t else ap if t == away_t else None
                    p = None if pts is None else 1 - phi((f(x["line"]) - pts) / G["sd_team"])
                status = "GAME" if p is not None else "TEAM_UNMATCHED"
        else:
            status = "NO_MODEL_MARKET_PRICE_RECORDED"
        rec["model_p_over"] = round(p, 5) if p is not None else None
        rec["status"] = status
        if p is not None and p_mkt is not None:
            rec["lean"] = "OVER/HOME/YES" if p > p_mkt else "UNDER/AWAY/NO"
            rec["model_minus_market"] = round(p - p_mkt, 5)
        elif not two:
            rec["status"] = status + "|NOT_TWO_SIDED"
            if p is not None and p_raw_one_sided is not None:   # conservative: compare with the vig-included price
                rec["lean"] = "OVER/YES_VS_RAW" if p > p_raw_one_sided else "NO_LEAN_BELOW_RAW_PRICE"
                rec["model_minus_raw"] = round(p - p_raw_one_sided, 5)
        census[rec["status"]] += 1
        out.append(rec)
    return out, dict(census)


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("fit"); a.add_argument("--stats", nargs="+", required=True)
    a.add_argument("--games", required=True); a.add_argument("--out", required=True)
    b = sub.add_parser("record"); b.add_argument("--capture", required=True); b.add_argument("--receipt", required=True)
    b.add_argument("--stats", nargs="+", required=True); b.add_argument("--games", required=True)
    b.add_argument("--params", required=True); b.add_argument("--season", type=int, required=True)
    b.add_argument("--week", type=int, required=True); b.add_argument("--out-local", required=True)
    b.add_argument("--out-public", required=True)
    x = ap.parse_args(argv)
    if x.cmd == "fit":
        stats = load_stats(x.stats)
        P = dict(schema="nfl-leans-params-v1", train=[min(TRAIN), max(TRAIN)], props=fit_props(stats),
                 game=fit_game(load_games(x.games)),
                 inputs_sha256={p.split("/")[-1]: hashlib.sha256(open(p, "rb").read()).hexdigest()
                                for p in x.stats + [x.games]})
        json.dump(P, open(x.out, "w"), indent=1)
        print(json.dumps({k: v for k, v in P.items() if k != "inputs_sha256"}, indent=1))
        return
    params = json.load(open(x.params))
    as_of = datetime.now(timezone.utc).isoformat()
    rows, census = record(x.capture, load_stats(x.stats), load_games(x.games), params, x.season, x.week, as_of)
    receipt = json.load(open(x.receipt))
    head = dict(schema="nfl-leans-record-v1", status="PAPER_0U_NON_COUNTED_LEANS_NOT_PLAYS", recorded_utc=as_of,
                params_sha256=hashlib.sha256(open(x.params, "rb").read()).hexdigest(),
                capture_sha256=hashlib.sha256(open(x.capture, "rb").read()).hexdigest(), receipt=receipt,
                census=census)
    json.dump(dict(head, rows=rows), open(x.out_local, "w"), indent=1)
    pub = [{k: v for k, v in r.items() if k not in ("dk_novig_p_over", "dk_raw_p_over_one_sided",
                                                                        "model_minus_market", "model_minus_raw")} for r in rows]
    json.dump(dict(head, note="No DK prices; dk_novig_p_over kept in the local file (sha256 recorded on commit).",
                   rows=pub), open(x.out_public, "w"), indent=1)
    print(json.dumps(census, indent=1))


if __name__ == "__main__":
    sys.exit(main())
