"""Is DraftKings out of line with other sportsbooks? PAPER / 0u. Offline; fetches nothing, places nothing.

    python ledger/book_check.py DRAFTKINGS.csv OTHER_BOOKS.csv

DRAFTKINGS.csv has ledger/owner_prices.py's columns. OTHER_BOOKS.csv has the same columns plus "book". Both are read off the
owner's own screenshots, and both are private. No model is used, so it covers any market that enough books post, props included.

The fair chance is the middle one of the other books' prices, each with its cut removed two ways and the LOWER kept. The other
books only judge DraftKings' price. They are never shown as DraftKings' and never fill in a missing DraftKings price.

A side is a CANDIDATE only if at least MIN_BOOKS separate books post both sides of the exact same bet, within MAX_AGE_MIN
minutes of the DraftKings price, they agree within MAX_SPREAD, and the bet is worth MIN_EV or more. Above MAX_EV it is
CHECK_PRICE: a misread number, an old line or a different bet is far more likely than a gift.

When fewer than MIN_BOOKS post the exact line of an NFL or FBS full-game spread or total, a book within 3 points is read at DraftKings'
line (ledger/line_move.py) and the result says so.

The five limits below are starting guesses, set before any real comparison was made. Nothing here has been graded: see
ledger/BOOK_CHECK_PLAN.md. A CANDIDATE is a paper note, not a bet.
"""
import csv, os, re, statistics, sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import line_move as L  # noqa: E402
from boost_check import SCOPE, dec, fair  # noqa: E402
from prediction_log import _american, _utc  # noqa: E402

MIN_BOOKS, MAX_AGE_MIN, MAX_SPREAD, MIN_EV, MAX_EV = 3, 10, 0.04, 0.02, 0.10
# Owner rule: NO ALTS EVER. An alternate line is never compared, even when it repeats the main line.
ALT_RE = re.compile(r"(?<![a-z])alt(?:ernate|\.)?(?=[^a-z]|$|spread|total|line|tt|ml)", re.I)
ALT_FLAG_KEYS = ("alt", "is_alt", "alternate", "is_alternate", "alternate_line", "is_alternate_line")
# Brands that share one odds feed or owner count once: two logos are not two opinions.
SAME_SOURCE = {"betrivers": "kambi", "sugarhouse": "kambi", "unibet": "kambi", "borgata": "betmgm", "williamhill": "caesars",
               "williamhillus": "caesars", "thescorebet": "espnbet", "lowvig": "betonlineag", "betonline": "betonlineag"}


def _source(book):
    name = "".join(c for c in str(book).lower() if c.isalnum())
    return SAME_SOURCE.get(name, name)


def _event_id(r):
    """The provider event ID. Comparisons need the exact same ID on both sides; a missing ID fails closed."""
    value = r.get("event_id")
    if not isinstance(value, str) or not value.strip():
        raise ValueError("NO_EVENT_ID: comparisons need the exact event ID")
    return value.strip()


def _refuse_alt(r):
    """Owner rule: NO ALTS. Refuse any row whose market is labelled or flagged as an alternate line."""
    if ALT_RE.search(str(r.get("market", ""))) or \
            any(r.get(k) not in (None, False, 0, "", "false", "False") for k in ALT_FLAG_KEYS):
        raise ValueError("NO_ALTS: alternate lines are never admitted (owner rule)")


def _clock(seen, now):
    """Fail closed on an observation after the evaluation time or older than MAX_AGE_MIN at evaluation."""
    if seen > now:
        raise ValueError("OBSERVED_AFTER_EVALUATION")
    if now - seen > timedelta(minutes=MAX_AGE_MIN):
        raise ValueError(f"STALE_AT_EVALUATION: more than {MAX_AGE_MIN} minutes before evaluation")


def _bet(r, side):
    line = (r["line_" + side] or "").strip()
    return (_event_id(r), r["sport"].strip(), r["game"].strip(), _utc(r["start_utc"]), r["market"].strip().lower(),
            r["side_" + side].strip().lower(), float(line) if line else None)


def _others(rows):
    """Each bet -> [(source, fair chance, time seen)], plus a reason for every price left out."""
    out, dropped = {}, []
    for r in rows:
        tag = f"{r.get('book')}: {r.get('game')} | {r.get('market')} | {r.get('side_a')} {r.get('line_a')}".strip()
        try:
            _refuse_alt(r)
            _event_id(r)
            source, seen, start = _source(r["book"]), _utc(r["seen_utc"]), _utc(r["start_utc"])
            if source in ("", "draftkings", "dk"):
                raise ValueError("NOT_ANOTHER_BOOK")
            if seen is None or start is None or seen >= start:
                raise ValueError("NOT_SEEN_BEFORE_START")
            if r["price_b"] == "NOT_OFFERED":
                raise ValueError("ONE_SIDE_ONLY: its cut cannot be removed")
            a, b = _american(r["price_a"]), _american(r["price_b"])
            pair = ((_bet(r, "a"), fair(a, b)), (_bet(r, "b"), fair(b, a)))
        except (ValueError, KeyError, AttributeError, TypeError) as exc:
            dropped.append((tag, str(exc) or type(exc).__name__)); continue
        for bet, chance in pair:
            out.setdefault(bet, []).append((source, chance, seen))
    return out, dropped


def _near(bet, others):
    """Prices for the same side at another line, read at this one. The nearest line of each book is used."""
    event_id, sport, game, start, market, who, line = bet
    if line is None or not L.known(sport, market):
        return []
    near = {}
    for b, quotes in others.items():
        if b[:6] == bet[:6] and b[6] is not None and abs(b[6] - line) <= L.MAX_MOVE:
            for source, chance, t in quotes:
                if source not in near or abs(b[6] - line) < abs(near[source][0] - line):
                    near[source] = (b[6], chance, t)
    side = who.split()[0] if market == "total" else who
    return [(s, L.moved(sport, market, side, x, c, line), t) for s, (x, c, t) in near.items()]


def _judge(r, side, others, now):
    """(status, reason, fair chance, value per $1, books used) for one DraftKings side."""
    _refuse_alt(r)
    _event_id(r)
    seen, start = _utc(r["seen_utc"]), _utc(r["start_utc"])
    if seen is None or start is None or seen >= start or start <= now:
        return "SKIPPED", "STARTED_OR_BAD_TIME", None, None, 0
    try:
        _clock(seen, now)
    except ValueError as exc:
        return "SKIPPED", str(exc), None, None, 0
    if any(SCOPE.excluded(t.strip()) for t in r["game"].split("@")):
        return "SKIPPED", SCOPE.EXCLUSION_REASON, None, None, 0
    price = _american(r["price_" + side])
    def voices(quotes):
        by = {}
        for source, chance, t in quotes:
            if t <= now and now - t <= timedelta(minutes=MAX_AGE_MIN) and abs(t - seen) <= timedelta(minutes=MAX_AGE_MIN):
                by.setdefault(source, []).append(chance)
        return {k: min(v) for k, v in by.items()}    # one voice per source, its least generous
    bet, moved = _bet(r, side), ""
    quotes = others.get(bet, []); by = voices(quotes)
    if len(by) < MIN_BOOKS:
        more = voices(_near(bet, others)); extra = len(set(more) - set(by))
        if extra and len(set(more) | set(by)) >= MIN_BOOKS:
            by, moved = {**more, **by}, f"{extra} of them read at this line from another one"
    if not by and not quotes:
        return "NO_PRICE", "NO_OTHER_BOOK_HAS_THIS_EXACT_BET", None, None, 0
    if len(by) < MIN_BOOKS:
        return "NO_PRICE", f"ONLY_{len(by)}_SEPARATE_BOOKS_WITHIN_{MAX_AGE_MIN}_MINUTES", None, None, len(by)
    p = statistics.median(by.values()); ev = p * dec(price) - 1
    if max(by.values()) - min(by.values()) > MAX_SPREAD:
        return "HELD", "; ".join(filter(None, ("BOOKS_DISAGREE", moved))), p, ev, len(by)
    if ev > MAX_EV:
        return "CHECK_PRICE", "TOO_GOOD: re-read the screenshot, the line and the bet", p, ev, len(by)
    if ev < MIN_EV:
        return "NO_EDGE", moved, p, ev, len(by)
    if r["market"].strip().lower() not in ("anytime td", "anytime touchdown", "anytime td scorer"):    # any price is allowed there
        limit = SCOPE.refusal((int(price),), moneyline=r["market"].strip().lower() in ("ml", "moneyline"))
        if limit:
            return "OUTSIDE_CARD_LIMITS", limit, p, ev, len(by)
    return "CANDIDATE", moved, p, ev, len(by)


def check(dk_rows, other_rows, now):
    """One result for every DraftKings side read, and a reason for every other price left out."""
    others, dropped = _others(other_rows)
    out, first = [], {}
    for r in dk_rows:
        for side in ("a",) if r["price_b"] == "NOT_OFFERED" else ("a", "b"):
            try:
                result, bet = _judge(r, side, others, now), _bet(r, side)
                if first.setdefault(bet, r["price_" + side]) != r["price_" + side]:
                    result = ("SKIPPED", "TWO_DRAFTKINGS_PRICES_FOR_ONE_BET", None, None, 0)
            except (ValueError, TypeError, AttributeError) as exc:
                result = ("SKIPPED", str(exc) or type(exc).__name__, None, None, 0)
            line = (r["line_" + side] or "").strip()
            out.append(dict(zip(("status", "reason", "fair_chance", "value", "books"), result), game=r["game"], market=r["market"],
                            bet=f"{r['side_' + side]} {line}".strip(), price=r["price_" + side], stake_u=0,
                            can_push=bool(line) and float(line) % 1 == 0 if line.lstrip("+-").replace(".", "", 1).isdigit() else False))
    return out, dropped


def report(dk_rows, other_rows, now):
    rows, dropped = check(dk_rows, other_rows, now)
    counts = {s: sum(r["status"] == s for r in rows) for s in dict.fromkeys(r["status"] for r in rows)}
    out = ["PAPER / 0u. Other books' view of DraftKings' prices. Not a prediction, and not yet graded.",
           f"{len(rows)} DraftKings sides read: " + ", ".join(f"{n} {s}" for s, n in counts.items())]
    for status in ("CANDIDATE", "CHECK_PRICE", "OUTSIDE_CARD_LIMITS", "HELD"):
        picked = sorted((r for r in rows if r["status"] == status), key=lambda r: -r["value"])
        out += ["", status] if picked else []
        for r in picked:
            out.append(f"  {r['bet']} ({r['game']}, {r['market']}) {r['price']}: {r['books']} books say {100 * r['fair_chance']:.1f}%, worth "
                       f"{'about ' if r['can_push'] else ''}{100 * r['value']:+.1f}% of the stake" + (f" [{r['reason']}]" if r["reason"] else ""))
    if not counts.get("CANDIDATE"):
        out += ["", "NO CANDIDATE."]
    rest = [f"no answer: {r['bet']} ({r['game']}, {r['market']}): {r['reason']}" for r in rows if r["status"] in ("SKIPPED", "NO_PRICE")]
    return "\n".join(out + ([""] if rest or dropped else []) + rest + [f"other price left out: {t}: {w}" for t, w in dropped])


def main(argv):
    if len(argv) != 2:
        print(__doc__); return 2
    with open(argv[0], newline="") as a, open(argv[1], newline="") as b:
        print(report(list(csv.DictReader(a)), list(csv.DictReader(b)), datetime.now(timezone.utc)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
