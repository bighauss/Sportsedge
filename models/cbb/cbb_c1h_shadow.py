"""C1H first-half challenger priced on run-it boards; on the card by owner ruling Dec 13 2026, UNVALIDATED. PAPER / 0u.

Frozen model: research/cbb_first_half/cbb_1h.py + fit_2025_26.json (PREREG_cbb_1h.md). This adapter
re-expresses the same pricing on the run-it board format and changes nothing frozen:
  mu_m1 = s_m * (-home FG spread),  mu_t1 = s_t * FG total,  1H team = (mu_t1 +/- mu_m1) / 2,
  normal with continuity correction (whole lines push), fitted TRAIN SDs.
The fit file is pinned by hash; a changed file fails closed. Since 2026-12-26 the card reads
fit_2025_26_v2_pregame.json (same fit_1h.py procedure and split, Torvik pre-game list instead of the leaked
cols 20/19); the v1 fit_2025_26.json stays as the preregistered forward-test file. Counted forward rows remain the
preregistered population (receipted morning captures) graded by cbb_1h.py, not this display.
1H moneyline (owner scope Dec 13 2026, amendment A3): home wins the half when the 1H margin exceeds 0.5
under the same normal; a tied half is assumed to push (TIE_PUSH_ASSUMED, DK two-way 1H ML rule not verified
here). Any other 1H market is reported NO_MODEL_C1H_SCOPE.
"""
import hashlib, json, math
from pathlib import Path

FIT_PATH = Path(__file__).resolve().parents[2] / "research" / "cbb_first_half" / "fit_2025_26_v2_pregame.json"
FIT_SHA256 = "d62fbcf281a6780a6f3889eac97e6419b0c0366e59ca0c9356b7399c0f389229"
STATUS = "C1H_ON_CARD_UNVALIDATED"
MARKETS = ("SPREAD", "TOTAL", "TT_HOME", "TT_AWAY", "ML")
TIE_RULE = "TIE_PUSH_ASSUMED"
SIDE_CONFLICT = "SIDE_ORIENTATION_CONFLICT_1H: the first half favours the other side than DK's full-game spread"
# Same admission rules as full-game rows (cbb_pricing.OVERROUND_RANGE / MAX_ABS_PRICE, half-point grid).
LINE_BOUNDS = {"SPREAD": (-40, 40), "TOTAL": (30, 120), "TT_HOME": (10, 65), "TT_AWAY": (10, 65)}
OVERROUND_RANGE, MAX_ABS_PRICE = (-0.005, 0.25), 5000


class FitTampered(ValueError):
    pass


def load_fit(path=FIT_PATH):
    raw = Path(path).read_bytes()
    if hashlib.sha256(raw).hexdigest() != FIT_SHA256:
        raise FitTampered("C1H_FIT_HASH_MISMATCH")
    j = json.loads(raw)
    return {"s_m": j["s_m"], "s_t": j["s_t"], "sd_m": j["train"]["sd_m1"],
            "sd_t": j["train"]["sd_t1"], "sd_tt": j["train"]["sd_tt1"]}


def _phi(z):
    return 0.5 * (1 + math.erf(z / math.sqrt(2)))


def _p_over(mu, sd, line):
    """Same as cbb_1h.p_over: (P over, P push)."""
    if line == int(line):
        return 1 - _phi((line + 0.5 - mu) / sd), _phi((line + 0.5 - mu) / sd) - _phi((line - 0.5 - mu) / sd)
    return 1 - _phi((line - mu) / sd), 0.0


def _american(v):
    o = float(str(v).strip().replace("−", "-"))
    if not math.isfinite(o) or -100 < o < 100 or o != int(o):
        raise ValueError("PRICE_INVALID")
    return o


def _line_ok(market, line):
    lo, hi = LINE_BOUNDS[market]
    return math.isfinite(line) and lo <= line <= hi and (line * 2) % 1 == 0


def _imp(o):
    return 100 / (o + 100) if o > 0 else -o / (-o + 100)


def _dec(o):
    return 1 + (o / 100 if o > 0 else 100 / -o)


def _key(b):
    if b.get("game_id"):
        return ("GAME", b["game_id"])
    eid = b.get("dk_event_id") or b.get("event_id")
    return eid or (str(b.get("away", "")).strip().lower(), str(b.get("home", "")).strip().lower())


def _rung_key(b):
    """(game, 1H market, line) of a two-sided first-half row; ML has one rung per game."""
    try:
        return _key(b), b.get("market"), None if b.get("market") == "ML" else float(b["line"])
    except (TypeError, ValueError, KeyError):
        return None                       # malformed line: refused as PRICE_INVALID below


def _reversed_halves(board_rows, anchors):
    """Games whose 1H spread, moneyline or team totals favour the other side than DK's full-game spread does.
    With several rungs the most even one speaks. Below a 3-point full-game spread rounding can explain it."""
    main = {}
    for b in board_rows:
        if b.get("sport") != "CBB" or b.get("period") != "1H" or b.get("market") not in ("SPREAD", "ML", "TT_HOME", "TT_AWAY"):
            continue
        try:
            pa, pb = _imp(_american(b["price_a"])), _imp(_american(b["price_b"]))
            line = None if b["market"] == "ML" else float(b["line"])
        except (TypeError, ValueError, KeyError):
            continue
        if line is not None and not _line_ok(b["market"], line):
            continue
        even = abs(pa / (pa + pb) - .5)
        slot = main.setdefault(_key(b), {})
        if b["market"] not in slot or even < slot[b["market"]][0]:
            slot[b["market"]] = (even, line, pa / (pa + pb))
    out = set()
    for k, m in main.items():
        spread = anchors.get(k, {}).get("SPREAD")
        if spread is None or abs(spread) < 3:
            continue
        home = 1 if spread < 0 else -1              # the full-game favourite
        votes = [-m["SPREAD"][1]] if "SPREAD" in m and abs(m["SPREAD"][1]) >= 1 else []
        if "ML" in m and abs(m["ML"][2] - .5) >= .05:
            votes.append(m["ML"][2] - .5)
        if "TT_HOME" in m and "TT_AWAY" in m and abs(m["TT_HOME"][1] - m["TT_AWAY"][1]) >= 1:
            votes.append(m["TT_HOME"][1] - m["TT_AWAY"][1])
        if any(v * home < 0 for v in votes):
            out.add(k)
    return out


def price(board_rows, *, totals_order, fit=None):
    """Return (rows, skipped). Side a = home (SPREAD) or over (TOTAL/TT). Two different FG main lines
    for one game (no single anchor) and repeated copies of one 1H rung are refused, never picked from."""
    fit = fit or load_fit()
    anchors, conflicted, rungs = {}, set(), {}
    for b in board_rows:
        if b.get("sport") == "CBB" and b.get("period", "FG") == "FG" and b.get("market") in ("SPREAD", "TOTAL"):
            try:
                line = float(b["line"])
            except (TypeError, ValueError):
                continue
            if not math.isfinite(line):
                continue
            if anchors.setdefault(_key(b), {}).setdefault(b["market"], line) != line:
                conflicted.add(_key(b))
        elif b.get("sport") == "CBB" and b.get("period") == "1H" and _rung_key(b):
            rungs[_rung_key(b)] = rungs.get(_rung_key(b), 0) + 1
    rows, skipped, reversed_half = [], [], _reversed_halves(board_rows, anchors)
    for b in board_rows:
        if b.get("sport") != "CBB" or b.get("period") != "1H":
            continue
        game, market = f"{b.get('away')} @ {b.get('home')}", b.get("market")

        def skip(reason):
            skipped.append({"game": game, "market": market, "line": b.get("line"), "reason": reason})

        if market not in MARKETS:
            skip("NO_MODEL_C1H_SCOPE"); continue
        a = anchors.get(_key(b), {})
        if "SPREAD" not in a or "TOTAL" not in a:
            skip("NO_FG_ANCHOR"); continue
        if _key(b) in conflicted:
            skip("FG_ANCHOR_AMBIGUOUS"); continue
        if rungs.get(_rung_key(b), 0) > 1:
            skip("DUPLICATE_1H_RUNG"); continue
        if market != "TOTAL" and _key(b) in reversed_half:
            skip(SIDE_CONFLICT); continue
        try:
            line = None if market == "ML" else float(b["line"])
            pa, pb = _american(b["price_a"]), _american(b["price_b"])
        except (TypeError, ValueError, KeyError):
            skip("PRICE_INVALID"); continue
        if line is not None and not _line_ok(market, line):
            skip("LINE_INVALID"); continue
        if max(abs(pa), abs(pb)) > MAX_ABS_PRICE:
            skip("PRICE_IMPLAUSIBLE"); continue
        if not OVERROUND_RANGE[0] <= _imp(pa) + _imp(pb) - 1 <= OVERROUND_RANGE[1]:
            skip("NOVIG_SUM_OUT_OF_RANGE"); continue
        if market not in ("SPREAD", "ML"):
            order = totals_order(b)
            if order is None:
                skip("TOTALS_ORDER_UNVERIFIED"); continue
            if order == "swap":
                pa, pb = pb, pa
        mu_m, mu_t = fit["s_m"] * (-a["SPREAD"]), fit["s_t"] * a["TOTAL"]
        if market == "ML":            # home wins the half: margin >= 1; tie (|margin| < 0.5) pushes
            p_a = 1 - _phi((0.5 - mu_m) / fit["sd_m"])
            p_b = _phi((-0.5 - mu_m) / fit["sd_m"])
            push = 1 - p_a - p_b
        elif market == "SPREAD":      # home covers when home margin + line > 0
            p_away, push = _p_over(-mu_m, fit["sd_m"], line)
            p_home = 1 - p_away - push
            p_a, p_b = p_home, p_away
        else:
            mu = mu_t if market == "TOTAL" else (mu_t + (mu_m if market == "TT_HOME" else -mu_m)) / 2
            p_a, push = _p_over(mu, fit["sd_t"] if market == "TOTAL" else fit["sd_tt"], line)
            p_b = 1 - p_a - push
        ia, ib = _imp(pa), _imp(pb)
        out = {"game": game, "market": market, "line": line, "status": STATUS,
               "mu": mu_m if market in ("SPREAD", "ML") else mu, "p_a": p_a, "p_b": p_b, "p_push": push,
               "market_a": ia / (ia + ib), "ev_a": p_a * _dec(pa) + push - 1, "ev_b": p_b * _dec(pb) + push - 1}
        sides = ("home", "away") if market in ("SPREAD", "ML") else ("over", "under")
        out["sides"] = sides
        out["price_" + sides[0]], out["price_" + sides[1]] = pa, pb
        if market == "ML":
            out["tie_rule"] = TIE_RULE
        for k in ("game_id", "captured_utc"):
            if b.get(k):
                out[k] = b[k]
        rows.append(out)
    return rows, skipped
