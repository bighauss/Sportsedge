"""C2H: CBB second-half and half-combination CHALLENGER priced on run-it boards. PAPER / 0u, UNVALIDATED.

Not wired into the card. Owner exclusions (Tennessee, Illinois teams) are applied by the caller.
Fit: research/cbb_second_half/fit_2025_26.json (fit_2h.py; PREREG in research/cbb_second_half/README.md),
pinned by hash; a changed file fails closed. Frozen C1H files are not used or changed.

Anchor: DraftKings' own FG main spread and total on the same board (NO_FG_ANCHOR otherwise):
  mu_m[k] = s_m[k] * (-home FG spread),  mu_t[k] = s_t[k] * FG total,  team = (mu_t +/- mu_m) / 2,  k in {1H, 2H}.
2H = everything after halftime, overtime included (OT_INCLUDED_ASSUMED: DK's "2nd half incl. OT" rule is
not verified in this repo). (1H, 2H) margins and totals are bivariate normal with fitted train SDs and
1H-2H residual correlations rho_m / rho_t; integer outcomes use a +/-0.5 continuity correction.

Board rows:
  period "2H", market SPREAD (line = home line, price_a home) / ML / TOTAL / TT_HOME / TT_AWAY (price_a over).
  period "COMBO", market + selection + price (one-sided):
    WIN_BOTH_HALVES      HOME | AWAY                 team wins 1H and 2H (tied half loses)
    COVER_BOTH_HALVES    HOME | AWAY                 needs DK 1H and 2H SPREAD half-point lines on the board
    HIGHEST_SCORING_HALF 1H | 2H | TIE               2H includes OT
    HT_FT                HOME/HOME ... AWAY/AWAY (9) FT draw = continuity mass at 0 (FT_DRAW_REGULATION_ASSUMED)
    WIN_MARGIN           HOME:1-5, AWAY:6-10, HOME:21+ (final incl OT; tie mass renormalised away)
    RACE_TO_X            refused NO_MODEL_NO_POSSESSION_DATA
"""
import hashlib, json, math
from pathlib import Path

FIT_PATH = Path(__file__).resolve().parents[2] / "research" / "cbb_second_half" / "fit_2025_26.json"
FIT_SHA256 = "ecec5277913958f42d3b3a1d7451044f46631b3abd000f4ced2653c42bebcc44"
STATUS = "C2H_CHALLENGER_UNVALIDATED"
OT_SCOPE = "OT_INCLUDED_ASSUMED"
TIE_RULE = "TIE_PUSH_ASSUMED"
HALF_MARKETS = ("SPREAD", "TOTAL", "TT_HOME", "TT_AWAY", "ML")
# Same half bands as the bridge. A 2H total of 148.5 is a full-game number and must not be priced.
HALF_LINE_BOUNDS = {"SPREAD": (-40, 40), "TOTAL": (35, 140), "TT_HOME": (10, 85), "TT_AWAY": (10, 85)}
RES = ("HOME", "TIE", "AWAY")
COMBO_SELECTIONS = {"WIN_BOTH_HALVES": ("HOME", "AWAY"), "COVER_BOTH_HALVES": ("HOME", "AWAY"),
                    "HIGHEST_SCORING_HALF": ("1H", "2H", "TIE"),
                    "HT_FT": tuple(f"{a}/{b}" for a in RES for b in RES)}
COMPLETE_GROUPS = ("HIGHEST_SCORING_HALF", "HT_FT")
INF = float("inf")


class FitTampered(ValueError):
    pass


def load_fit(path=FIT_PATH):
    raw = Path(path).read_bytes()
    if hashlib.sha256(raw).hexdigest() != FIT_SHA256:
        raise FitTampered("C2H_FIT_HASH_MISMATCH")
    j = json.loads(raw); h1, h2 = j["halves"]["1H"], j["halves"]["2H_OT"]
    return {"s_m1": h1["s_m"], "s_t1": h1["s_t"], "sd_m1": h1["train"]["sd_m"], "sd_t1": h1["train"]["sd_t"],
            "sd_tt1": h1["train"]["sd_tt"], "s_m2": h2["s_m"], "s_t2": h2["s_t"], "sd_m2": h2["train"]["sd_m"],
            "sd_t2": h2["train"]["sd_t"], "sd_tt2": h2["train"]["sd_tt"], "rho_m": j["rho_m"], "rho_t": j["rho_t"]}


def _phi(z):
    return 0.5 * (1 + math.erf(z / math.sqrt(2)))


def _cdf(x, mu, sd):
    return 1.0 if x == INF else 0.0 if x == -INF else _phi((x - mu) / sd)


def _p_over(mu, sd, line):
    """(P over, P push) for an integer outcome; whole lines push."""
    if line == int(line):
        return 1 - _phi((line + 0.5 - mu) / sd), _phi((line + 0.5 - mu) / sd) - _phi((line - 0.5 - mu) / sd)
    return 1 - _phi((line - mu) / sd), 0.0


def rect(mx, sx, my, sy, rho, x0, x1, y0, y1, n=2000):
    """P(x0 < X < x1, y0 < Y < y1) for a bivariate normal (Simpson over X, exact conditional over Y)."""
    lo, hi = max(x0, mx - 9 * sx), min(x1, mx + 9 * sx)
    if hi <= lo:
        return 0.0
    sc, h, tot = sy * math.sqrt(1 - rho * rho), (hi - lo) / n, 0.0
    for i in range(n + 1):
        x = lo + i * h
        c = my + rho * sy / sx * (x - mx)
        f = math.exp(-0.5 * ((x - mx) / sx) ** 2) / (sx * math.sqrt(2 * math.pi)) * (_cdf(y1, c, sc) - _cdf(y0, c, sc))
        tot += f * (1 if i in (0, n) else 4 if i % 2 else 2)
    return tot * h / 3


def means(fit, spread, total):
    return {"m1": fit["s_m1"] * -spread, "m2": fit["s_m2"] * -spread, "t1": fit["s_t1"] * total, "t2": fit["s_t2"] * total}


def _bands(sel):
    """'HOME:1-5' / 'AWAY:21+' -> home-margin interval (continuity-corrected)."""
    side, rng = sel.split(":")
    if side not in ("HOME", "AWAY"):
        raise ValueError
    a, b = (rng[:-1], None) if rng.endswith("+") else rng.split("-")
    a, b = int(a), (INF if b is None else int(b))
    if a < 1 or b < a:
        raise ValueError
    lo, hi = a - 0.5, b + 0.5
    return (lo, hi) if side == "HOME" else (-hi, -lo)


def combo_prob(fit, mu, market, sel, lines=None):
    """Model probability for one COMBO selection. Returns (p, labels)."""
    sm1, sm2, r = fit["sd_m1"], fit["sd_m2"], fit["rho_m"]
    if market == "WIN_BOTH_HALVES":
        if sel == "HOME":
            return rect(mu["m1"], sm1, mu["m2"], sm2, r, 0.5, INF, 0.5, INF), [OT_SCOPE]
        return rect(mu["m1"], sm1, mu["m2"], sm2, r, -INF, -0.5, -INF, -0.5), [OT_SCOPE]
    if market == "COVER_BOTH_HALVES":
        l1, l2 = lines                     # home lines; home covers when margin + line > 0
        if sel == "HOME":
            return rect(mu["m1"], sm1, mu["m2"], sm2, r, -l1, INF, -l2, INF), [OT_SCOPE]
        return rect(mu["m1"], sm1, mu["m2"], sm2, r, -INF, -l1, -INF, -l2), [OT_SCOPE]
    if market == "HIGHEST_SCORING_HALF":      # D = T2 - T1
        st1, st2 = fit["sd_t1"], fit["sd_t2"]
        md, sd = mu["t2"] - mu["t1"], math.sqrt(st1 ** 2 + st2 ** 2 - 2 * fit["rho_t"] * st1 * st2)
        p = {"2H": 1 - _phi((0.5 - md) / sd), "1H": _phi((-0.5 - md) / sd)}
        p["TIE"] = 1 - p["1H"] - p["2H"]
        return p[sel], [OT_SCOPE]
    if market == "HT_FT":                     # X = M1, F = M1 + M2
        sf = math.sqrt(sm1 ** 2 + sm2 ** 2 + 2 * r * sm1 * sm2)
        rho_xf = (sm1 ** 2 + r * sm1 * sm2) / (sm1 * sf)
        cut = {"HOME": (0.5, INF), "TIE": (-0.5, 0.5), "AWAY": (-INF, -0.5)}
        a, b = sel.split("/")
        return (rect(mu["m1"], sm1, mu["m1"] + mu["m2"], sf, rho_xf, *cut[a], *cut[b]),
                [OT_SCOPE, "FT_DRAW_REGULATION_ASSUMED"])
    if market == "WIN_MARGIN":
        sf = math.sqrt(sm1 ** 2 + sm2 ** 2 + 2 * r * sm1 * sm2); mf = mu["m1"] + mu["m2"]
        lo, hi = _bands(sel)
        tie = _cdf(0.5, mf, sf) - _cdf(-0.5, mf, sf)
        return (_cdf(hi, mf, sf) - _cdf(lo, mf, sf)) / (1 - tie), [OT_SCOPE, "TIE_MASS_RENORMALISED"]
    raise KeyError(market)


def _american(v):
    o = float(str(v).strip().replace("−", "-"))
    if not math.isfinite(o) or -100 < o < 100:
        raise ValueError("PRICE_INVALID")
    return o


def _imp(o):
    return 100 / (o + 100) if o > 0 else -o / (-o + 100)


def _dec(o):
    return 1 + (o / 100 if o > 0 else 100 / -o)


def _key(b):
    if b.get("game_id"):
        return ("GAME", b["game_id"])
    eid = b.get("dk_event_id") or b.get("event_id")
    return eid or (str(b.get("away", "")).strip().lower(), str(b.get("home", "")).strip().lower())


def price(board_rows, *, totals_order, fit=None):
    """Return (rows, skipped). 2H: side a = home (SPREAD/ML) or over (TOTAL/TT). COMBO: one row per selection."""
    fit = fit or load_fit()
    anchors, half_lines, conflicts = {}, {}, set()
    for b in board_rows:
        if b.get("sport") != "CBB" or b.get("market") not in ("SPREAD", "TOTAL"):
            continue
        per = b.get("period", "FG")
        try:
            v = float(b["line"])
        except (TypeError, ValueError, KeyError):
            continue
        if per == "FG":
            key = _key(b)
            slot = anchors.setdefault(key, {})
            prior = slot.get(b["market"])
            if prior is None:
                slot[b["market"]] = v
            elif prior != v:
                conflicts.add(key)
        elif per in ("1H", "2H") and b["market"] == "SPREAD":
            half_lines.setdefault(_key(b), {}).setdefault(per, set()).add(v)
    rows, skipped, combos = [], [], []
    for b in board_rows:
        per = b.get("period")
        if b.get("sport") != "CBB" or per not in ("2H", "COMBO"):
            continue
        game, market = f"{b.get('away')} @ {b.get('home')}", b.get("market")

        def skip(reason):
            skipped.append({"game": game, "period": per, "market": market, "line": b.get("line"),
                            "selection": b.get("selection"), "reason": reason})

        if per == "COMBO" and market == "RACE_TO_X":
            skip("NO_MODEL_NO_POSSESSION_DATA"); continue
        if (per == "2H" and market not in HALF_MARKETS) or \
                (per == "COMBO" and market not in COMBO_SELECTIONS and market != "WIN_MARGIN"):
            skip("NO_MODEL_C2H_SCOPE"); continue
        if _key(b) in conflicts:
            skip("FG_ANCHOR_CONFLICT"); continue
        a = anchors.get(_key(b), {})
        if "SPREAD" not in a or "TOTAL" not in a:
            skip("NO_FG_ANCHOR"); continue
        mu = means(fit, a["SPREAD"], a["TOTAL"])
        if per == "COMBO":
            sel = str(b.get("selection", "")).strip().upper()
            try:
                o = _american(b["price"])
            except (TypeError, ValueError, KeyError):
                skip("PRICE_INVALID"); continue
            lines = None
            if market == "COVER_BOTH_HALVES":
                hl = half_lines.get(_key(b), {})
                if any(len(hl.get(k, ())) != 1 for k in ("1H", "2H")):
                    skip("NO_DK_HALF_LINES"); continue
                lines = (next(iter(hl["1H"])), next(iter(hl["2H"])))
                if any(x == int(x) for x in lines):
                    skip("WHOLE_HALF_LINE_UNSUPPORTED"); continue
            try:
                if market != "WIN_MARGIN" and sel not in COMBO_SELECTIONS[market]:
                    raise ValueError
                p, labels = combo_prob(fit, mu, market, sel, lines)
            except (ValueError, IndexError):
                skip("SELECTION_INVALID"); continue
            out = {"game": game, "period": "COMBO", "market": market, "selection": sel, "status": STATUS,
                   "labels": labels, "p": p, "price": o, "implied": _imp(o), "ev": p * _dec(o) - 1,
                   "_k": _key(b)}
            if lines:
                out["half_lines"] = list(lines)
            for k in ("game_id", "captured_utc"):
                if b.get(k):
                    out[k] = b[k]
            combos.append(out); continue
        try:
            line = None if market == "ML" else float(b["line"])
            pa, pb = _american(b["price_a"]), _american(b["price_b"])
        except (TypeError, ValueError, KeyError):
            skip("PRICE_INVALID"); continue
        if market != "ML":
            lo, hi = HALF_LINE_BOUNDS[market]
            if not math.isfinite(line) or not lo <= line <= hi:
                skip("LINE_INVALID"); continue
        if market not in ("SPREAD", "ML"):
            order = totals_order(b)
            if order is None:
                skip("TOTALS_ORDER_UNVERIFIED"); continue
            if order == "swap":
                pa, pb = pb, pa
        if market == "ML":
            p_a = 1 - _phi((0.5 - mu["m2"]) / fit["sd_m2"]); p_b = _phi((-0.5 - mu["m2"]) / fit["sd_m2"])
            push, m = 1 - p_a - p_b, mu["m2"]
        elif market == "SPREAD":
            p_b, push = _p_over(-mu["m2"], fit["sd_m2"], line)
            p_a, m = 1 - p_b - push, mu["m2"]
        else:
            m = mu["t2"] if market == "TOTAL" else (mu["t2"] + (mu["m2"] if market == "TT_HOME" else -mu["m2"])) / 2
            p_a, push = _p_over(m, fit["sd_t2"] if market == "TOTAL" else fit["sd_tt2"], line)
            p_b = 1 - p_a - push
        ia, ib = _imp(pa), _imp(pb)
        out = {"game": game, "period": "2H", "market": market, "line": line, "status": STATUS, "labels": [OT_SCOPE],
               "mu": m, "p_a": p_a, "p_b": p_b, "p_push": push, "market_a": ia / (ia + ib),
               "ev_a": p_a * _dec(pa) + push - 1, "ev_b": p_b * _dec(pb) + push - 1}
        sides = ("home", "away") if market in ("SPREAD", "ML") else ("over", "under")
        out["sides"] = sides
        out["price_" + sides[0]], out["price_" + sides[1]] = pa, pb
        if market == "ML":
            out["labels"] = [OT_SCOPE, TIE_RULE]
        for k in ("game_id", "captured_utc"):
            if b.get(k):
                out[k] = b[k]
        rows.append(out)
    groups = {}
    for c in combos:
        groups.setdefault((c["_k"], c["market"]), []).append(c)
    for (_, mk), g in groups.items():
        sels = [c["selection"] for c in g]
        full = mk in COMPLETE_GROUPS and sorted(sels) == sorted(COMBO_SELECTIONS[mk])
        tot = sum(c["implied"] for c in g)
        for c in g:
            c.pop("_k")
            c["market_p"] = c["implied"] / tot if full else None
            c["market_basis"] = "DK_NO_VIG_FULL_GROUP" if full else "VIG_INCLUSIVE_PARTIAL_GROUP"
            rows.append(c)
    return rows, skipped
