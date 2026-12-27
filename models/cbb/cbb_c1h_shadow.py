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
    """Return (rows, skipped). Side a = home (SPREAD) or over (TOTAL/TT)."""
    fit = fit or load_fit()
    anchors, ambiguous = {}, set()
    for b in board_rows:
        if b.get("sport") == "CBB" and b.get("period", "FG") == "FG" and b.get("market") in ("SPREAD", "TOTAL"):
            try:
                v = float(b["line"])
            except (TypeError, ValueError):
                continue
            # Rusty Bill repair R2 (Dec 25 2026): two DISTINCT FG lines for the
            # same game+market make the anchor ambiguous — the old setdefault
            # silently resolved first-wins. Identical duplicates stay fine.
            cur = anchors.setdefault(_key(b), {})
            if b["market"] in cur and cur[b["market"]] != v:
                ambiguous.add(_key(b))
            else:
                cur[b["market"]] = v
    rows, skipped = [], []
    for b in board_rows:
        if b.get("sport") != "CBB" or b.get("period") != "1H":
            continue
        game, market = f"{b.get('away')} @ {b.get('home')}", b.get("market")

        def skip(reason):
            skipped.append({"game": game, "market": market, "line": b.get("line"), "reason": reason})

        if market not in MARKETS:
            skip("NO_MODEL_C1H_SCOPE"); continue
        if _key(b) in ambiguous:
            skip("FG_ANCHOR_AMBIGUOUS"); continue
        a = anchors.get(_key(b), {})
        if "SPREAD" not in a or "TOTAL" not in a:
            skip("NO_FG_ANCHOR"); continue
        try:
            line = None if market == "ML" else float(b["line"])
            pa, pb = _american(b["price_a"]), _american(b["price_b"])
        except (TypeError, ValueError, KeyError):
            skip("PRICE_INVALID"); continue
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
