"""What is a DraftKings promo worth, and which bet uses it best? PAPER / 0u. Offline; places nothing.

    python ledger/boost_check.py PROMO.json PRICES.csv

PRICES.csv has ledger/owner_prices.py's columns, read off the owner's screenshots. The fair chance is DraftKings' own
price with its cut removed two ways (proportional and power); every value uses the LOWER chance, so a bet passes only if
it is worth more than it costs under both. No model probability is used. This does not test whether DraftKings is right.

PROMO.json: {"kind": ..., "max_stake": dollars, optional "min_odds": american, "min_legs": n, "sports": [...], "markets": [...]}
  profit_boost  "boost_pct": 30, optional "max_extra": dollars     profit is multiplied, the stake is not
  bonus_bet     the stake is not returned with a win; value is dollars on the full max_stake
  no_sweat      a losing stake comes back as a bonus bet; "bonus_worth": what $1 of bonus is worth to you (0 to 1)
A single whole-number line can push. We have no push chance here, so its dollar value is shown as "at most": a push only shrinks it.
Unstated terms are refused, not guessed. Same-game parlays need a joint price model we do not have: NO_MODEL.
"""
import csv, itertools, json, math, os, sys
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "models", "common")]
import owner_price_scope as SCOPE  # noqa: E402
from prediction_log import _american, _utc  # noqa: E402

KINDS = {"profit_boost": {"boost_pct"}, "bonus_bet": set(), "no_sweat": {"bonus_worth"}}
OPTIONAL = {"kind", "max_stake", "min_odds", "min_legs", "sports", "markets"}
POOL, MAX_LEGS = 40, 4


def dec(a):
    return 1 + (a / 100 if a > 0 else 100 / -a)


def american(d):
    return round(100 * (d - 1)) if d >= 2 else round(-100 / (d - 1))


def fair(a, b):
    """Lower of the proportional and power no-vig chances for the first side."""
    x, y = 1 / dec(a), 1 / dec(b)
    if not 1 < x + y < 1.35:
        raise ValueError("PRICES_NOT_A_PAIR")
    lo, hi = 1.0, 20.0
    for _ in range(80):
        k = (lo + hi) / 2
        lo, hi = (k, hi) if x ** k + y ** k > 1 else (lo, k)
    return min(x / (x + y), x ** lo)


def check_promo(p):
    extra = {"max_extra"} if p.get("kind") == "profit_boost" else set()
    if p.get("kind") not in KINDS or not KINDS[p["kind"]] <= set(p) or set(p) - OPTIONAL - KINDS[p["kind"]] - extra:
        raise ValueError("PROMO_TERMS_INVALID")
    num = lambda k: type(p[k]) in (int, float) and math.isfinite(p[k]) and p[k] > 0  # noqa: E731
    if not all(num(k) for k in ("max_stake", "boost_pct", "max_extra", "bonus_worth") if k in p) or "max_stake" not in p:
        raise ValueError("PROMO_TERMS_INVALID")
    if p.get("bonus_worth", 1) > 1 or type(p.get("min_legs", 1)) is not int or not 1 <= p.get("min_legs", 1) <= MAX_LEGS:
        raise ValueError("PROMO_TERMS_INVALID")
    if "min_odds" in p:
        _american(p["min_odds"])


def value(promo, d, chance):
    """Expected dollars at the full promo stake, for a bet at decimal price d with this chance to win."""
    s, win = promo["max_stake"], promo["max_stake"] * (d - 1)
    if promo["kind"] == "profit_boost":
        return chance * (win + min(win * promo["boost_pct"] / 100, promo.get("max_extra", math.inf))) - (1 - chance) * s
    if promo["kind"] == "bonus_bet":
        return chance * win
    return chance * win - (1 - chance) * s * (1 - promo["bonus_worth"])


def _solve(f, lo, hi):
    """Smallest x in [lo, hi] with f(x) >= 0 for increasing f, else None."""
    if f(hi) < 0:
        return None
    for _ in range(80):
        m = (lo + hi) / 2
        lo, hi = (lo, m) if f(m) >= 0 else (m, hi)
    return hi


def legs(promo, rows, now):
    """Every side with a fair chance, plus a reason for every side left out."""
    out, skipped = [], []
    for r in rows:
        why, tag = None, f"{r['game']} | {r['market']}"
        start = _utc(r["start_utc"])
        if start is None or start <= now:
            why = "STARTED_OR_NO_START_TIME"
        elif r["price_b"] == "NOT_OFFERED":
            why = "NO_FAIR_PRICE: DraftKings shows one side only"
        elif any(SCOPE.excluded(t.strip()) for t in r["game"].split("@")):
            why = SCOPE.EXCLUSION_REASON
        elif r["sport"] not in promo.get("sports", [r["sport"]]) or r["market"] not in promo.get("markets", [r["market"]]):
            why = "NOT_ELIGIBLE_FOR_PROMO"
        if why:
            skipped.append((tag, why)); continue
        a, b = int(_american(r["price_a"])), int(_american(r["price_b"]))   # owner_price_scope ignores non-integers
        for side, line, mine, other in (("a", r["line_a"], a, b), ("b", r["line_b"], b, a)):
            name = r["side_" + side]
            out.append({"game": r["game"], "event_id": r["event_id"], "bet": f"{name} {line}".strip() if line and line not in name else name,
                        "price": mine, "d": dec(mine), "chance": fair(mine, other), "push": bool(line) and float(line) % 1 == 0,
                        "limit": SCOPE.refusal((mine,), moneyline=r["market"].lower() in ("ml", "moneyline"))})
    return out, skipped


def rank(promo, rows, now):
    check_promo(promo)
    pool, skipped = legs(promo, rows, now)
    n, out = promo.get("min_legs", 1), []
    if promo["kind"] == "bonus_bet":   # a push can forfeit the bonus and we have no push chance here
        skipped += [(f"{x['game']} | {x['bet']}", "PUSH_POSSIBLE: not priced for a bonus bet") for x in pool if x["push"]]
        pool = [x for x in pool if not x["push"]]
    if n > 1:   # a push drops a leg and can void the promo, so whole-number lines stay out of parlays
        pool = sorted((x for x in pool if not x["push"]), key=lambda x: -x["chance"] * x["d"])
        if len(pool) > POOL:
            skipped.append((f"{len(pool) - POOL} sides", f"POOL_LIMIT: only the {POOL} lowest-cut sides were combined"))
        pool = pool[:POOL]
    for c in itertools.combinations(pool, n):
        if len({x["event_id"] for x in c}) < n:
            continue
        d, p = math.prod(x["d"] for x in c), math.prod(x["chance"] for x in c)
        if "min_odds" in promo and d < dec(_american(promo["min_odds"])) - 1e-9:
            continue
        v = value(promo, d, p)
        floor = _solve(lambda q: value(promo, q, p), 1.0001, d) if v >= 0 and promo["kind"] != "bonus_bet" else None
        limit = next((x["limit"] for x in c if x["limit"]), None) or (SCOPE.MAX_REASON if american(d) > SCOPE.MAX_PLAY_PRICE else None)
        out.append({"bet": " + ".join(x["bet"] for x in c), "game": " + ".join(x["game"] for x in c), "price": american(d),
                    "fair_chance": p, "value": v, "value_without": promo["max_stake"] * (p * d - 1),
                    "chance_needed": _solve(lambda q: value(promo, d, q), 0.0, 1.0), "worst_ok_price": american(floor) if floor else None,
                    "push_possible": any(x["push"] for x in c), "outside_card_limits": limit, "stake_u": 0})
    return sorted(out, key=lambda x: -x["value"]), skipped


def report(promo, rows, now):
    ranked, skipped = rank(promo, rows, now)
    good = [r for r in ranked if r["value"] > 0]
    ok = [r for r in good if not r["outside_card_limits"]]
    out = [f"PAPER / 0u. Value is per ${promo['max_stake']:g} at DraftKings' own fair odds, not a prediction.",
           f"{len(ranked)} bets checked, {len(good)} worth more than they cost, {len(ok)} of those inside your card limits."]
    for title, rs in (("Inside your limits", ok), ("Outside your limits (information only)", [r for r in good if r["outside_card_limits"]])):
        out += ["", title + ":"] if rs else []
        for r in rs[:5]:
            out.append(f"  {r['bet']} ({r['game']}) {r['price']:+d}: wins {100 * r['fair_chance']:.1f}%, worth {'at most ' if r['push_possible'] else ''}{r['value']:+.2f} "
                       f"({r['value_without']:+.2f} without the promo)" + (f", pass if worse than {r['worst_ok_price']:+d}" if r["worst_ok_price"] else "")
                       + (", can push" if r["push_possible"] else ""))
    if not ok:
        out += ["", "NO PLAY inside your limits."]
    out += [""] + [f"left out: {t}: {w}" for t, w in skipped] if skipped else []
    return "\n".join(out)


def main(argv):
    if len(argv) != 2:
        print(__doc__); return 2
    with open(argv[0]) as f:
        promo = json.load(f)
    with open(argv[1], newline="") as f:
        print(report(promo, list(csv.DictReader(f)), datetime.now(timezone.utc)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
