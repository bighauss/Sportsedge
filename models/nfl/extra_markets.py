"""NFL team totals and alternate lines from the same game forecast (owner go: "Go ahead with NFL team totals
and alts"). PAPER / 0u. Adds no fitted parameter to FG markets: every SD comes from the constants the runner
already prices with.

Board section `extra` (one offer pair per row, DK only):
  {"book": "DK", "game": "AWAY@HOME", "market": "Team Total" | "1H Team Total", "team": T, "line": x, "over": o, "under": u}
  {"book": "DK", "game": ..., "market": "Alt Spread" | "1H Alt Spread", "team": T, "line": -7.5, "odds": o, "opp_odds": o2}
  {"book": "DK", "game": ..., "market": "Alt Total" | "1H Alt Total", "line": x, "over": o, "under": u}
`opp_odds` is the opponent's price at the mirrored line. A missing side is priced one-sided with the
ledger's assumed vig and labelled `vig_basis=ASSUMED_ONE_SIDED`.

Pricing:
- FG team total: discretized Normal(team projection, sd), sd = sqrt((sd_margin^2 + sd_total^2) / 4) from
  `game_model_r2/dist.json` (9.49). Walk-forward 2016-2026: 80% coverage 0.80; a key-weighted variant
  FAILED its preregistered test (research/nfl_team_totals/PREREG_ttk.md).
- 1H team total: TT-K key-weighted PMF (EXPERIMENTAL; narrow PASS, see `team_totals/ttk_1h_weights.json`),
  mean 0.5 x team projection, sd 9.5 / sqrt(2).
- FG alt spread: the same key-weighted margin PMF as `reprice_r2`; FG alt total: the same Normal with push.
- 1H alt spread / total: the ledger's 1H Normal (SD_1H) on half the FG margin / total.
"""
import json
import math
from pathlib import Path
from statistics import NormalDist

import runit_ledger as L

HERE = Path(__file__).resolve().parent
N = NormalDist()
R2_DIST = json.loads((HERE / "game_model_r2" / "dist.json").read_text())
TTK_1H = json.loads((HERE / "team_totals" / "ttk_1h_weights.json").read_text())
SD_M, SD_T = R2_DIST["sd_margin_fit_2016_2020"], R2_DIST["sd_total_fit_2016_2020"]
SD_TT = math.sqrt((SD_M ** 2 + SD_T ** 2) / 4)
SD_TT_1H = L.SD_1H / math.sqrt(2)
KEY_W = {int(k): v for k, v in R2_DIST["key_weights"].items()}
TTK_W = {int(k): v for k, v in TTK_1H["weights"].items()}
MARKETS = ("Team Total", "1H Team Total", "Alt Spread", "1H Alt Spread", "Alt Total", "1H Alt Total")
KMAX = 70


def team_pmf(mu, sd, weights=None):
    c = [N.cdf((k + .5 - mu) / sd) for k in range(KMAX + 1)]
    p = [c[0]] + [c[k] - c[k - 1] for k in range(1, KMAX + 1)]
    p[-1] += 1 - c[-1]
    if weights:
        p = [v * weights.get(k, 1.0) for k, v in enumerate(p)]
        t = sum(p)
        p = [v / t for v in p]
    return p


def over_under(pmf, line):
    """(P over, P under, P push) for a score PMF indexed from 0."""
    over = sum(v for k, v in enumerate(pmf) if k > line + 1e-9)
    push = pmf[int(line)] if line == int(line) and 0 <= line <= KMAX else 0.0
    return over, 1 - over - push, push


def margin_pmf(mu):
    vals = {k: max(0.0, N.cdf((k + .5 - mu) / SD_M) - N.cdf((k - .5 - mu) / SD_M)) * KEY_W.get(abs(k), 1.0)
            for k in range(-70, 71)}
    t = sum(vals.values())
    return {k: v / t for k, v in vals.items()}


def _prices(x):
    m = x["market"]
    if "Spread" in m:
        return x.get("odds"), x.get("opp_odds")
    return x.get("over"), x.get("under")


def _market_p(a, b):
    if L._american(a) and L._american(b):
        pa, pb = L.nv(a, b)
        return pa, pb, "TWO_SIDED"
    one = lambda o: L.imp(o) / L.ONE_SIDED_VIG if L._american(o) else None
    return one(a), one(b), "ASSUMED_ONE_SIDED"


def _reject(x, i, reason):
    text = lambda k: str(x.get(k)) if isinstance(x, dict) else "?"  # noqa: E731  a list here would crash every later lookup
    return dict(game=text("game"), kind="game", market=text("market"), selection=f"extra input #{i}",
                odds=None, status="rejected_input", reject_reason=reason, qualifies=False, on_image=False,
                display_rank=None, model_p=None)


def _bad(x, games):
    if not isinstance(x, dict):
        return "NOT_A_DICT"
    if x.get("market") not in MARKETS:
        return f"NO_MODEL:unsupported_market:{x.get('market')}"
    if not isinstance(x.get("game"), str) or x["game"] not in games:
        return "NO_MAIN_GAME: game not on the priced board"
    if not L._num(x.get("line")) or x["line"] * 2 != int(x["line"] * 2) or (x["market"].endswith("Total") and x["line"] < 0):
        return "BAD_LINE"
    g = games[x["game"]]
    if ("Team" in x["market"] or "Spread" in x["market"]) and x.get("team") not in (g["away"], g["home"]):
        return "BAD_TEAM: team is neither side of the game"
    a, b = _prices(x)
    if not (L._american(a) or L._american(b)):
        return "NO_PRICE"
    if L._american(a) and L._american(b):
        return L.pair_refusal(a, b) or None
    return None


def priced_pair(x, g, proj):
    """[(selection, odds, p_win, p_push, market_p, proj_value, pricing)] for one extra offer pair."""
    ap, hp = proj
    m, line = x["market"], float(x["line"])
    a, b = _prices(x)
    pa, pb, basis = _market_p(a, b)
    h1 = m.startswith("1H")
    pre = "1H " if h1 else ""
    if "Team Total" in m:
        mu = (hp if x["team"] == g["home"] else ap) * (0.5 if h1 else 1.0)
        pmf = team_pmf(mu, SD_TT_1H, TTK_W) if h1 else team_pmf(mu, SD_TT)
        o, u, push = over_under(pmf, line)
        pr = "TTK_1H_EXPERIMENTAL" if h1 else "NORMAL_SD_TT_CONSISTENT"
        t = x["team"]
        return [(f"{t} {pre}TT Over {line:g}", a, o, push, pa, mu, pr),
                (f"{t} {pre}TT Under {line:g}", b, u, push, pb, mu, pr)], basis
    if "Total" in m:
        T = (ap + hp) * (0.5 if h1 else 1.0)
        if h1:
            o, push = L.cover(T, L.SD_1H, line)
            pr = "NORMAL_SD_1H"
        else:
            if line == int(line):
                hi, lo = N.cdf((line + .5 - T) / SD_T), N.cdf((line - .5 - T) / SD_T)
                o, push = 1 - hi, hi - lo
            else:
                o, push = 1 - N.cdf((line - T) / SD_T), 0.0
            pr = "R2_NORMAL_SD_TOTAL"
        return [(f"{pre}Over {line:g}", a, o, push, pa, T, pr),
                (f"{pre}Under {line:g}", b, 1 - o - push, push, pb, T, pr)], basis
    # alt spread: team at `line`, opponent at -line
    home = x["team"] == g["home"]
    opp = g["away"] if home else g["home"]
    M = (hp - ap) * (0.5 if h1 else 1.0)
    tm = M if home else -M                     # team's projected margin
    if h1:
        w, push = L.cover(tm, L.SD_1H, -line)
        pr = "NORMAL_SD_1H"
    else:
        pm = margin_pmf(hp - ap)
        sgn = 1 if home else -1
        w = sum(v for k, v in pm.items() if sgn * k + line > 1e-9)
        push = sum(v for k, v in pm.items() if abs(sgn * k + line) < 1e-9)
        pr = "R2_KEYWEIGHTED"
    return [(f"{x['team']} {pre}{line:+g}", a, w, push, pa, tm, pr),
            (f"{opp} {pre}{-line:+g}", b, 1 - w - push, push, pb, -tm, pr)], basis


def reversed_ladders(extra, games):
    """Input indexes of alternate ladders (3+ different lines of one game/market/team, two-sided) whose first
    side gets likelier as the line gets harder: Over and Under (or the teams) are swapped in the capture."""
    ladders = {}
    for i, x in enumerate(extra):
        if _bad(x, games) or not all(L._american(o) for o in _prices(x)):
            continue
        p, line = L.nv(*_prices(x))[0], float(x["line"])
        spread, team = "Spread" in x["market"], x.get("team")
        if spread and team != games[x["game"]]["home"]:      # one ladder per game, seen from the home side
            p, line, team = 1 - p, -line, games[x["game"]]["home"]
        ladders.setdefault((x["game"], x["market"], team if spread or "Team" in x["market"] else None), []).append(
            (line if spread else -line, p, i))               # x rises as the first side gets easier
    out = set()
    for pts in ladders.values():
        if len({a for a, _, _ in pts}) < 3:
            continue
        ma, mp = sum(a for a, _, _ in pts) / len(pts), sum(p for _, p, _ in pts) / len(pts)
        if sum((a - ma) * (p - mp) for a, p, _ in pts) < 0:
            out |= {i for _, _, i in pts}
    return out


def repeats(extra, games):
    """{input index: reason} for one offer sent more than once: exact copies after the first are dropped by name;
    at different prices nobody knows which is current, so every copy is held (as for games and props)."""
    seen = {}
    for i, x in enumerate(extra):
        if _bad(x, games):
            continue
        m, line, (a, b) = x["market"], float(x["line"]), _prices(x)
        team = x["team"] if "Team" in m or "Spread" in m else None
        if "Spread" in m and team != games[x["game"]]["home"]:       # the same line written from the other team's side
            team, line, a, b = games[x["game"]]["home"], -line, b, a
        seen.setdefault((x["game"], m, team, line), []).append((i, (a, b)))
    out = {}
    for copies in seen.values():
        if len({q for _, q in copies}) > 1:
            out.update({i: "conflicting_duplicate_offer" for i, _ in copies})
        else:
            out.update({i: "duplicate_offer" for i, _ in copies[1:]})
    return out


def extra_rows(extra, games, forecasts):
    """Rows for the `extra` board section, in input order, with the ledger's v3 qualification rule
    (2% <= raw EV <= 25% and blended EV > 0) and its projection-direction filter for totals."""
    out = []
    swapped, repeated = reversed_ladders(extra, games), repeats(extra, games)
    for i, x in enumerate(extra):
        why = _bad(x, games)
        if why is None and i in swapped:
            why = "LADDER_SIDES_REVERSED"
        why = why or repeated.get(i)
        if why is None and x["game"] not in forecasts:
            why = "NO_PROJECTION"
        if why:
            out.append(_reject(x, i, why))
            continue
        g = games[x["game"]]
        pairs, basis = priced_pair(x, g, forecasts[x["game"]])
        for (sel, odds, pw, pp, mkp, pv, pricing), other in zip(pairs, _prices(x)[::-1]):
            if not L._american(odds):
                out.append(dict(game=x["game"], kind="game", market=x["market"], selection=sel, odds=None,
                                status="rejected_input", reject_reason="NO_PRICE:side_not_on_board", qualifies=False,
                                on_image=False, display_rank=None, model_p=None))
                continue
            r = L._row(x["game"], x["market"], sel, odds, pw, pp, mkp, f"proj {pv:.1f}", pricing=pricing,
                       vig_basis=basis, other_side_odds=other if L._american(other) else None, proj_value=pv, line=float(x["line"]), extra_input_index=i)
            if "Total" in x["market"]:
                over = " Over " in f" {sel} "
                if not (pv > r["line"] if over else pv < r["line"]):
                    r["status"] = "filtered_contradicts_projection"
                    r["reject_reason"] = f"projection {pv:.3f} not on {'Over' if over else 'Under'} side of {r['line']}"
            if r["status"] is None:
                if L.EV_MIN <= r["raw_ev"] <= L.EV_MAX and r["blended_ev"] > 0:
                    r["qualifies"], r["status"] = True, "on_card"
                else:
                    r["status"] = ("held_outlier_ev_gt_25pct" if r["raw_ev"] > L.EV_MAX else
                                   "below_2pct" if r["raw_ev"] < L.EV_MIN else "blended_ev_not_positive")
            out.append(r)
    return out
