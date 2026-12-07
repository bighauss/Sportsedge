"""SportsEdge CBB "run it" model (stdlib only). All weights are UNTESTED starting values.

Data: barttorvik.com (free). KenPom is NOT used.

TEAM CSV columns (barttorvik team_results.csv style; aliases accepted, case-insensitive):
  team, games (G), adjoe, adjde, adj_t (adjt/tempo), efg_o, efg_d, tov_o, tov_d (TO%),
  orb_o, orb_d (OR%/DR-allowed), ftr_o, ftr_d, three_pa_rate (3PR), three_p_o, three_p_d,
  pre_adjoe, pre_adjde, pre_adj_t (optional preseason priors), venue_hca (optional), altitude (0/1 optional),
  as_of (optional YYYY-MM-DD snapshot vintage; see PIT contract below)
PLAYER CSV (barttorvik getadvstats csv style): player, team, mpg (min_per), usg, pts40, reb40, ast40, tpm40, rank_in_usage (optional),
  as_of (optional vintage, as above)
GAMES CSV: game_id, date (optional YYYY-MM-DD), home, away, neutral(0/1), away_tz_diff, away_b2b(0/1), home_b2b(0/1)
INJURIES CSV: team, player, status (out/doubtful/questionable), role (top2/rotation),
  as_of (optional vintage, as above)

PIT contract (snapshot vintages): a snapshot file's vintage is the freshest
as_of among its rows (a partially dated or unparseable file is a hard error).
A game carrying a date is priced only when every provided snapshot's vintage
is known and strictly before the game date; otherwise the game is refused
(dropped as SNAPSHOT_VINTAGE_UNSUPPORTED) -- an injury or rating recorded
after a game can no longer move that game's card. A dated snapshot likewise
cannot price an undated game. Fully undated legacy inputs (no as_of, no game
dates) keep the historical behavior: with no dates anywhere there is nothing
to check against. Production inputs MUST carry the stamps (the bundled
samples do); undated files are a legacy/test path only, and producers stamp
as_of on every snapshot row and date on every game row at production time.

Market-free projection contract: projections are produced ONLY from the
team/player/injury snapshots (project_game / project_prop and their helpers
read no market input of any kind -- no odds, no lines, no prices). The odds
and prop-odds files below are consumed afterwards, by the pricing/record
layer only (model_prob / price_row), to evaluate the already-fixed
projections against captured prices; nothing from them can move a
projection, and no emitted probability blends model and market. Card rows
are ranked by model probability only; there is no EV filter in this
producer -- selection against prices is a downstream layer's job.
ODDS CSV: game_id, market, side, line, price_american, opp_price_american
  market in: ml, spread, total, team_total_home, team_total_away, h1_total, h1_spread
  side in: home/away/over/under.  For spread line is from `side` perspective (home -5.5).
PROP ODDS CSV: game_id, player, stat (pts/reb/ast/tpm), line, over_price, under_price
"""
import csv, datetime as _dt, math, os, sys

LEAGUE = dict(oe=105.0, tempo=67.5, three_p=0.34, efg=0.50, tov=0.18, orb=0.29, ftr=0.32)
K_REG = 12.0           # regression to league mean, games
K_3P = 30.0            # 3P% regressed harder
PRESEASON_FADE = 12.0  # games until preseason prior fully faded
HCA_DEFAULT = 3.0
ALT_TEAMS = {"BYU": 1.0, "Utah": 1.0, "Colorado": 1.0, "Air Force": 1.5, "Wyoming": 1.5,
             "New Mexico": 1.0, "Utah St.": 1.25, "Utah St": 1.25, "Colorado St.": 1.0, "Denver": 0.75, "Nevada": 0.5, "Weber St.": 0.75}
SD_MARGIN, SD_TOTAL, SD_TT, SD_H1, H1_FRAC = 11.0, 11.0, 8.0, 8.0, 0.47
PROP_ELAST = dict(pts=0.6, reb=0.6, ast=0.6, tpm=0.5)
PROP_SD_FRAC = dict(pts=0.33, reb=0.40, ast=0.45, tpm=0.65)

ALIASES = {"team": ["team"], "games": ["games", "g"], "adjoe": ["adjoe", "adj_o", "adjo"],
           "adjde": ["adjde", "adj_d", "adjd"], "adj_t": ["adj_t", "adjt", "tempo", "adj t."],
           "efg_o": ["efg_o", "efg%", "efg"], "efg_d": ["efg_d", "efgd%", "efgd"],
           "tov_o": ["tov_o", "tor", "to%"], "tov_d": ["tov_d", "tord"],
           "orb_o": ["orb_o", "orb", "or%"], "orb_d": ["orb_d", "drb", "ord"],
           "ftr_o": ["ftr_o", "ftr"], "ftr_d": ["ftr_d", "ftrd"],
           "three_pa_rate": ["three_pa_rate", "3pr", "3par"], "three_p_o": ["three_p_o", "3p_o", "3p%"],
           "three_p_d": ["three_p_d", "3p_d", "3pd%"], "pre_adjoe": ["pre_adjoe"], "pre_adjde": ["pre_adjde"],
           "pre_adj_t": ["pre_adj_t"], "venue_hca": ["venue_hca"], "altitude": ["altitude"],
           "player": ["player", "player_name"], "mpg": ["mpg", "min_per", "min"], "usg": ["usg", "usg%"],
           "pts40": ["pts40"], "reb40": ["reb40"], "ast40": ["ast40"], "tpm40": ["tpm40", "3pm40"]}

def _f(x, d=None):
    try: return float(x)
    except (TypeError, ValueError): return d

def _norm(row):
    low = {k.strip().lower(): v for k, v in row.items() if k}
    out = dict(low)
    for canon, al in ALIASES.items():
        for a in al:
            if a in low and low[a] not in (None, ""):
                out[canon] = low[a]; break
    return out

def read_csv(path):
    if not path or not os.path.exists(path): return []
    with open(path, newline="", encoding="utf-8-sig") as fh:
        return [_norm(r) for r in csv.DictReader(fh)]

def load_teams(path):
    t = {}
    for r in read_csv(path):
        t[r["team"]] = {k: (_f(v) if k != "team" else v) for k, v in r.items()}
    return t

def load_players(path):
    p = {}
    for r in read_csv(path):
        for k in ("mpg", "usg", "pts40", "reb40", "ast40", "tpm40"): r[k] = _f(r.get(k), 0.0)
        p.setdefault(r["team"], []).append(r)
    for team, lst in p.items():
        lst.sort(key=lambda x: -x["usg"] * x["mpg"])
        for i, x in enumerate(lst): x["usage_rank"] = i + 1
    return p

# ---------- PIT snapshot vintages (F2 guard) ----------
def _provided(path):
    return bool(path) and os.path.exists(path)

def _snapshot_vintage(rows, name):
    """Vintage of one snapshot file: the freshest as_of among its rows.
    None when the file carries no as_of at all (undated). A partially dated
    or unparseable file is a hard error -- fail closed, never guess."""
    vals = [(r.get("as_of") or "").strip() for r in rows]
    if not any(vals): return None
    if not all(vals): raise ValueError(f"SNAPSHOT_VINTAGE_PARTIAL:{name}")
    try: return max(_dt.date.fromisoformat(v) for v in vals)
    except ValueError: raise ValueError(f"SNAPSHOT_VINTAGE_UNPARSEABLE:{name}")

def _game_date(g):
    v = (g.get("date") or "").strip()
    if not v: return None
    try: return _dt.date.fromisoformat(v)
    except ValueError: raise ValueError(f"GAME_DATE_UNPARSEABLE:{g.get('game_id')}")

def _snapshot_supports(gdate, vintages):
    """Can these snapshots price a game on gdate? vintages maps every
    PROVIDED snapshot source to its vintage date (or None if undated)."""
    if gdate is None:
        # No game date to check: only the fully undated legacy path is allowed.
        return all(v is None for v in vintages.values())
    # A dated game needs every provided snapshot dated and strictly pre-game.
    return all(v is not None and v < gdate for v in vintages.values())

# ---------- math ----------
def ncdf(x): return 0.5 * (1 + math.erf(x / math.sqrt(2)))
def am_to_dec(a): a = float(a); return 1 + (a / 100 if a > 0 else 100 / -a)
def am_to_imp(a): return 1 / am_to_dec(a)
def novig(a, b):
    pa, pb = am_to_imp(a), am_to_imp(b); return pa / (pa + pb)
def p_over(mean, line, sd): return 1 - ncdf((line - mean) / sd)

def regress(val, lg, games, k):
    if val is None: return lg
    w = games / (games + k); return w * val + (1 - w) * lg

def blend_prior(cur, pre, games):
    if pre is None or cur is None: return cur
    w = min(1.0, games / PRESEASON_FADE); return w * cur + (1 - w) * pre

# ---------- projection ----------
def team_eff(t):
    g = t.get("games") or 0
    o = blend_prior(t.get("adjoe"), t.get("pre_adjoe"), g)
    d = blend_prior(t.get("adjde"), t.get("pre_adjde"), g)
    tp = blend_prior(t.get("adj_t"), t.get("pre_adj_t"), g)
    return o or LEAGUE["oe"], d or LEAGUE["oe"], tp or LEAGUE["tempo"], g

def ratings_ppp(off, de):
    o, _, _, _ = team_eff(off); _, d, _, _ = team_eff(de)
    return o * d / LEAGUE["oe"] / 100.0

def matchup_ppp(off, de):
    """Advanced-stats leg: four factors + 3P matchup, regressed (k=12, 3P k=30)."""
    g = min(off.get("games") or 0, de.get("games") or 0)
    R = lambda key, t, lg: regress(t.get(key), lg * (100 if key not in ("adjoe",) else 1), t.get("games") or 0, K_REG)
    efg = (R("efg_o", off, LEAGUE["efg"]) + R("efg_d", de, LEAGUE["efg"])) / 2 - 100 * LEAGUE["efg"]
    tov = (R("tov_o", off, LEAGUE["tov"]) + R("tov_d", de, LEAGUE["tov"])) / 2 - 100 * LEAGUE["tov"]
    orb = (R("orb_o", off, LEAGUE["orb"]) + R("orb_d", de, LEAGUE["orb"])) / 2 - 100 * LEAGUE["orb"]
    ftr = (R("ftr_o", off, LEAGUE["ftr"]) + R("ftr_d", de, LEAGUE["ftr"])) / 2 - 100 * LEAGUE["ftr"]
    # 3P: heavy regression, opp 3P defense, scaled by 3PA rate
    p3o = regress(off.get("three_p_o"), 100 * LEAGUE["three_p"], off.get("games") or 0, K_3P)
    p3d = regress(de.get("three_p_d"), 100 * LEAGUE["three_p"], de.get("games") or 0, K_3P)
    par = (off.get("three_pa_rate") or 38.0) / 100
    three_adj = par * ((p3o + p3d) / 2 - 100 * LEAGUE["three_p"]) * 3 * 0.01 * 0.6  # pts/poss beyond eFG overlap
    ppp = LEAGUE["oe"] / 100 + 0.018 * efg - 0.012 * tov + 0.005 * orb + 0.002 * ftr + three_adj * 0.25
    return ppp

def possessions(h, a):
    _, _, th, _ = team_eff(h); _, _, ta, _ = team_eff(a)
    return th * ta / LEAGUE["tempo"]

def adjustments(game, home, away, inj, players):
    notes, adj = [], {"home": 0.0, "away": 0.0}
    neutral = int(_f(game.get("neutral"), 0) or 0)
    if not neutral:
        hca = home.get("venue_hca") or HCA_DEFAULT
        hca = max(2.0, min(4.5, hca))
        adj["home"] += hca / 2; adj["away"] -= hca / 2; notes.append(f"HCA {hca:+.1f}")
        alt = ALT_TEAMS.get(home["team"], 0.0) or (home.get("altitude") or 0)
        if alt: adj["home"] += alt / 2; adj["away"] -= alt / 2; notes.append(f"altitude {alt:+.2f}")
    if (_f(game.get("away_tz_diff"), 0) or 0) >= 2 or int(_f(game.get("away_b2b"), 0) or 0):
        adj["away"] -= 0.75; notes.append("away travel/b2b -0.75")
    if int(_f(game.get("home_b2b"), 0) or 0): adj["home"] -= 0.75; notes.append("home b2b -0.75")
    for side, t in (("home", home), ("away", away)):
        for i in inj.get(t["team"], []):
            st = i.get("status", "").lower()
            mult = 1.0 if st == "out" else 0.6 if st == "doubtful" else 0.25 if st == "questionable" else 0
            role = i.get("role") or ""
            if not role:
                pr = next((p for p in players.get(t["team"], []) if p["player"] == i["player"]), None)
                role = "top2" if pr and pr["usage_rank"] <= 2 else "rotation"
            pen = (3.0 if role == "top2" else 0.75) * mult  # midpoints of -2..-4 / -0.5..-1
            adj[side] -= pen; notes.append(f"{t['team']} {i['player']} {st} -{pen:.2f}")
    return adj, notes

def project_game(game, teams, inj, players):
    h, a = teams[game["home"]], teams[game["away"]]
    poss = possessions(h, a)
    ph = 0.5 * ratings_ppp(h, a) + 0.5 * matchup_ppp(h, a)
    pa = 0.5 * ratings_ppp(a, h) + 0.5 * matchup_ppp(a, h)
    adj, notes = adjustments(game, h, a, inj, players)
    hp, ap = ph * poss + adj["home"], pa * poss + adj["away"]
    return dict(home_pts=hp, away_pts=ap, margin=hp - ap, total=hp + ap, poss=poss, notes=notes)

# ---------- pricing ----------
def model_prob(proj, market, side, line):
    tempo_scale = math.sqrt(proj["poss"] / LEAGUE["tempo"])
    m, t = proj["margin"], proj["total"]
    if market == "ml":
        p = 1 - ncdf(-m / SD_MARGIN); return p if side == "home" else 1 - p
    if market == "spread":   # line from side perspective
        mm = m if side == "home" else -m
        return 1 - ncdf((-line - mm) / SD_MARGIN)
    if market == "total":
        p = p_over(t, line, SD_TOTAL * tempo_scale); return p if side == "over" else 1 - p
    if market.startswith("team_total"):
        mean = proj["home_pts"] if market.endswith("home") else proj["away_pts"]
        p = p_over(mean, line, SD_TT); return p if side == "over" else 1 - p
    if market == "h1_total":
        p = p_over(H1_FRAC * t, line, SD_H1); return p if side == "over" else 1 - p
    if market == "h1_spread":
        mm = H1_FRAC * (m if side == "home" else -m)
        return 1 - ncdf((-line - mm) / (SD_H1 * 0.85))
    raise ValueError(market)

def projection_for(proj, market):
    return {"total": proj["total"], "team_total_home": proj["home_pts"],
            "team_total_away": proj["away_pts"], "h1_total": H1_FRAC * proj["total"]}.get(market)

def stars(ev):
    """Legacy compatibility: unvalidated EV cannot establish a confidence rating."""
    return None

def price_row(p_model, price, opp_price):
    # Both *observed* sides are required: a single implied probability contains vig.
    if opp_price in (None, "") or price in (None, ""):
        raise ValueError("NO_VIG_REQUIRES_TWO_CAPTURED_PRICES")
    for item in (price, opp_price):
        v = float(item)
        if not math.isfinite(v) or v != int(v) or abs(v) < 100:
            raise ValueError("INVALID_AMERICAN_PRICE")
    dec = am_to_dec(price)
    pm = novig(price, opp_price)
    # model_p is the producer's probability, market-free by construction.
    # market_p is recorded as the market's own no-vig number for the
    # downstream pricer; the two are never blended in this module.
    return dict(model_p=p_model, market_p=pm, raw_ev=p_model * dec - 1)


def captured_opposite(o, odds):
    """Validate actual reciprocal two-sided prices for the same captured market."""
    gid, mk, side = o["game_id"], o["market"], o["side"].lower()
    sides = {"home": "away", "away": "home"} if mk in ("ml", "spread") else {"over": "under", "under": "over"}
    if side not in sides:
        raise ValueError("UNKNOWN_MARKET_SIDE")
    raw_line = o.get("line")
    l1 = float(raw_line) if raw_line not in ("", None) else 0.0
    candidate = []
    for r in odds:
        if r is o or r["game_id"] != gid or r["market"] != mk or r["side"].lower() != sides[side]:
            continue
        rl = r.get("line")
        l2 = float(rl) if rl not in ("", None) else 0.0
        if (mk == "spread" and abs(l1 + l2) < 1e-9) or (mk != "spread" and abs(l1 - l2) < 1e-9):
            candidate.append(r)
    if len(candidate) != 1:
        raise ValueError("MISSING_OR_AMBIGUOUS_OPPOSITE_QUOTE")
    cp = candidate[0]["price_american"]
    declared = o.get("opp_price_american")
    if declared not in ("", None) and float(declared) != float(cp):
        raise ValueError("DECLARED_OPPOSING_PRICE_MISMATCH")
    return cp

def contradicts(side, line, proj_val):
    if proj_val is None: return False
    return (side == "under" and line < proj_val) or (side == "over" and line > proj_val)

# ---------- props ----------
def project_prop(pl, stat, team_proj_pts, team_base_pts, opp, players_team):
    base = pl[stat + "40"] * pl["mpg"] / 40.0
    ratio = team_proj_pts / team_base_pts if team_base_pts else 1.0
    mean = base * (1 + PROP_ELAST[stat] * (ratio - 1))
    if stat == "tpm" and opp:
        p3d = regress(opp.get("three_p_d"), 34.0, opp.get("games") or 0, K_3P)
        mean *= p3d / 34.0
    return mean

def resolve_prop_player(game, prop, players):
    """Fail-closed name/optional-ID lookup restricted to the exact event teams.

    The standalone CSV model does not authenticate roster observations.
    Never resolve a same-name player from a different game by first match.
    """
    teams = (game["home"], game["away"])
    team_hint = (prop.get("team") or "").strip()
    player_hint = (prop.get("player") or "").strip()
    id_hint = (prop.get("player_id") or "").strip()
    if team_hint and team_hint not in teams:
        return None, "PROP_TEAM_NOT_IN_EVENT"
    if not player_hint and not id_hint:
        return None, "PROP_SUBJECT_MISSING"
    matches = [
        p for team in teams if not team_hint or team == team_hint
        for p in players.get(team, [])
        if (not player_hint or p.get("player") == player_hint)
        and (not id_hint or str(p.get("player_id") or "").strip() == id_hint)
    ]
    if len(matches) != 1:
        return None, "AMBIGUOUS_PROP_PLAYER" if matches else "PROP_PLAYER_NOT_ON_EVENT_ROSTER"
    return matches[0], None


def run_card(inputs, out_dir="."):
    teams = load_teams(inputs["teams"]); players = load_players(inputs.get("players"))
    games = read_csv(inputs["games"]); inj = {}
    inj_rows = read_csv(inputs.get("injuries"))
    for r in inj_rows: inj.setdefault(r["team"], []).append(r)
    odds = read_csv(inputs.get("odds")); props = read_csv(inputs.get("props"))
    # PIT vintage gate: refuse any game the snapshots cannot support (above).
    vintages = {}
    if _provided(inputs["teams"]): vintages["teams"] = _snapshot_vintage(read_csv(inputs["teams"]), "teams")
    if _provided(inputs.get("players")): vintages["players"] = _snapshot_vintage(read_csv(inputs.get("players")), "players")
    if _provided(inputs.get("injuries")): vintages["injuries"] = _snapshot_vintage(inj_rows, "injuries")
    rows, dropped, projs = [], [], {}
    for g in games:
        gd = _game_date(g)
        if not _snapshot_supports(gd, vintages):
            dropped.append(f"SNAPSHOT_VINTAGE_UNSUPPORTED:{g['game_id']}:game_date={gd}:"
                           + ",".join(f"{k}={v}" for k, v in sorted(vintages.items())))
            continue
        pj = project_game(g, teams, inj, players); projs[g["game_id"]] = (g, pj)
    for o in odds:
        if o["game_id"] not in projs:
            dropped.append(f"EVENT_NOT_PROJECTED:{o['game_id']}:{o['market']}"); continue
        g, pj = projs[o["game_id"]]; line = _f(o.get("line"), 0.0)
        mk, sd = o["market"], o["side"]
        pv = projection_for(pj, mk)
        label = f"{g['away']}@{g['home']} {mk} {sd} {line:g}" if mk != "ml" else f"{g['away']}@{g['home']} ML {g[sd]}"
        if contradicts(sd, line, pv): dropped.append(label); continue
        try:
            opposite_price = captured_opposite(o, odds)
            pr = price_row(model_prob(pj, mk, sd, line), o["price_american"], opposite_price)
        except (ValueError, TypeError, OverflowError) as exc:
            dropped.append(f"{label} NO_PRICE_PAIR:{exc}")
            continue
        rows.append(dict(type="game", game_id=o["game_id"], bet=label, side=sd, line=line, price=o["price_american"], proj=pv, **pr))
    for p in props:
        if p.get("game_id") not in projs:
            dropped.append(f"PROP_EVENT_NOT_FOUND:{p.get('game_id')}:{p.get('player')}")
            continue
        g, pj = projs[p["game_id"]]
        pl, reason = resolve_prop_player(g, p, players)
        if reason:
            dropped.append(f"{reason}:{p.get('game_id')}:{p.get('player')}")
            continue
        out_names = {i["player"] for i in inj.get(pl["team"], []) if i.get("status", "").lower() == "out"}
        if pl["player"] in out_names: continue
        home_side = pl["team"] == g["home"]
        tp = pj["home_pts"] if home_side else pj["away_pts"]
        opp = teams[g["away"] if home_side else g["home"]]
        own = teams[pl["team"]]; o_, _, _, _ = team_eff(own)
        base_pts = o_ / 100 * pj["poss"]
        mean_model = project_prop(pl, p["stat"], tp, base_pts, opp, players.get(pl["team"]))
        line = _f(p["line"])
        sdv = max(0.8, PROP_SD_FRAC[p["stat"]] * max(mean_model, line))
        # The emitted prop projection is the model's own mean. The market
        # line is used only to evaluate that fixed projection (p_over at
        # the line); no market-implied mean is computed or blended in.
        mean = mean_model
        po = p_over(mean, line, sdv)
        for sd, price, opp_price, pm in (("over", p["over_price"], p["under_price"], po), ("under", p["under_price"], p["over_price"], 1 - po)):
            lab = f"{p['player']} {sd} {line:g} {p['stat']}"
            if contradicts(sd, line, mean): dropped.append(lab); continue
            pr = price_row(pm, price, opp_price)
            rows.append(dict(type="prop", game_id=p["game_id"], bet=lab, side=sd, line=line, price=price, proj=mean, team=pl["team"], **pr))
    # No EV filter and no market-based ranking in the producer: rows are
    # ranked by the model's own probability only. Selecting rows against
    # prices is the downstream pricing layer's job.
    rows.sort(key=lambda r: -r["model_p"])
    for r in rows:
        r["stars"] = stars(r["model_p"])
        r["confidence_label"] = "UNVALIDATED"
        r["status"] = "PAPER_0U"
    stacks = _stacks(rows, projs)
    _write(rows, dropped, projs, stacks, out_dir)
    return dict(rows=rows, dropped=dropped, projections=projs, stacks=stacks)

def _stacks(rows, projs):
    """Same-signal stacks: >=2 plays in one game pointing the same direction (e.g. over + team total over + overs on props)."""
    out = {}
    for r in rows:
        b = r["bet"]
        sig = "over" if " over " in b else "under" if " under " in b else None
        if sig: out.setdefault((r["game_id"], sig), []).append(b)
    return {f"{k[0]}:{k[1]}": v for k, v in out.items() if len(v) >= 2}

def _write(rows, dropped, projs, stacks, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    cols = ["rank", "stars", "type", "bet", "price", "proj", "model_p", "market_p", "raw_ev", "confidence_label", "status"]
    with open(os.path.join(out_dir, "cbb_card.csv"), "w", newline="") as fh:
        w = csv.writer(fh); w.writerow(cols)
        for i, r in enumerate(rows, 1):
            w.writerow([i, r["stars"], r["type"], r["bet"], r["price"], "" if r["proj"] is None else f"{r['proj']:.1f}"] +
                       [f"{r[c]:.4f}" for c in ("model_p", "market_p", "raw_ev")] + [r["confidence_label"], r["status"]])
    L = ["# SportsEdge CBB Run It Card", "", "## Projections", "| Game | Home | Away | Total | Poss | Notes |", "|---|---|---|---|---|---|"]
    for gid, (g, p) in projs.items():
        L.append(f"| {g['away']}@{g['home']} | {p['home_pts']:.1f} | {p['away_pts']:.1f} | {p['total']:.1f} | {p['poss']:.1f} | {'; '.join(p['notes'])} |")
    L += ["", "## Research estimates (ranked by model probability; PAPER / 0u)", "Unvalidated model probabilities; not verified confidence.", "| # | Rating | Bet | Price | Model% | Market% | Raw EV |", "|---|---|---|---|---|---|---|"]
    for i, r in enumerate(rows, 1):
        L.append(f"| {i} | UNRATED | {r['bet']} | {r['price']} | {100*r['model_p']:.1f}% | {100*r['market_p']:.1f}% | {100*r['raw_ev']:+.1f}% |")
    L += ["", "## Same-signal stacks (correlated; research only)"] + [f"- {k}: {', '.join(v)}" for k, v in stacks.items()]
    L += ["", f"## Dropped (contradict projection): {len(dropped)}"] + [f"- {d}" for d in dropped]
    with open(os.path.join(out_dir, "cbb_card.md"), "w") as fh: fh.write("\n".join(L) + "\n")

if __name__ == "__main__":
    d = sys.argv[1] if len(sys.argv) > 1 else "samples"
    res = run_card({k: os.path.join(d, f"{k}.csv") for k in ("teams", "players", "games", "injuries", "odds", "props")}, out_dir=sys.argv[2] if len(sys.argv) > 2 else "out")
    print(f"{len(res['rows'])} plays, {len(res['dropped'])} dropped")
