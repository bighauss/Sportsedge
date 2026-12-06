"""EV-doubt flag for card rows (owner go #57, 2026-12-06: build + test spec only, NOT adopted). PAPER / 0u.

A diagnostic, never a model change: sportsedge_v5.py, card probabilities and rankings are untouched. A row is flagged
EV_DOUBT when its claimed edge is implausibly large against a ~4-7% DK margin. Fixed before any forward data:
  EV_GE_10PCT   model_p * decimal(price) - 1 >= 0.10  (recomputed from model_p and price; the card's `ev` is not trusted)
Prices must be canonical American odds (A3.1, audit #57 c7449148301): an integer (not bool), finite, |price| >= 100
and <= 100000. 0, +50, NaN, inf, 1.5, "abc" are INVALID_PRICE, never flagged or scored.

Heuristics, reported separately, never part of the A3 primary test and NOT proof of correlation:
  DIRECTIONAL_STACK   >= 2 rows in one game with the same Under/Over direction (one opinion counted several times)
  SAME_SIDE_STACK     >= 2 spread/ML rows in one game backing the same team (full game, 1H or alt; A3.1)
  DUPLICATE_IDENTITY  the same (sport, game, pick) listed more than once (A3.1)

  annotate --card picks.csv --out flagged.csv     # LOCAL file (holds prices); prints counts only
"""
import argparse, collections, csv, json, math, re

EV_DOUBT = 0.10
MAX_ABS_PRICE = 100000


def price_ok(p):
    return (isinstance(p, (int, float)) and not isinstance(p, bool) and math.isfinite(p) and p == int(p)
            and 100 <= abs(p) <= MAX_ABS_PRICE)


def parse_price(v):
    """Canonical American price from a number or a CSV string, else None."""
    if isinstance(v, str):
        v = v.strip()
        if not re.fullmatch(r"[+-]?\d+", v):
            return None
        v = int(v)
    return v if price_ok(v) else None


def dec(american):
    if not price_ok(american):
        raise ValueError(f"invalid American price {american!r}")
    return 1 + american / 100 if american > 0 else 1 + 100 / abs(american)


def ev(model_p, price):
    return float(model_p) * dec(price) - 1


def ev_doubt(row):
    return ev(row["model_p"], row["price"]) >= EV_DOUBT


def direction(pick):
    p = pick or ""
    return "UNDER" if re.search(r"\bUnder\b", p) else "OVER" if re.search(r"\bOver\b", p) else None


def side_team(pick):
    """Team backed by a spread/ML pick ('1H Southern Miss +10.5' -> 'Southern Miss'), else None."""
    p = (pick or "").strip()
    if direction(p):
        return None
    p = re.sub(r"^1H\s+", "", p)
    m = re.fullmatch(r"(.+?)\s+(?:ML|[+-]\d+(?:\.\d+)?)", p)
    return m.group(1).strip() if m else None


def _groups(rows, keyf, game_key):
    g = collections.defaultdict(list)
    for i, r in enumerate(rows):
        k = keyf(r)
        if k is not None:
            g[(r.get("sport"), r[game_key], k)].append(i)
    return {i for v in g.values() if len(v) >= 2 for i in v}


def stacks(rows, game_key="game"):
    return _groups(rows, lambda r: direction(r.get("pick")), game_key)


def side_stacks(rows, game_key="game"):
    return _groups(rows, lambda r: side_team(r.get("pick")), game_key)


def duplicates(rows, game_key="game"):
    return _groups(rows, lambda r: (r.get("pick") or "").strip() or None, game_key)


def annotate(a):
    with open(a.card, newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    st, ss, du = stacks(rows), side_stacks(rows), duplicates(rows)
    cnt = collections.Counter()
    for i, r in enumerate(rows):
        why, p = [], parse_price(r.get("price"))
        try:
            mp = float(r.get("model_p"))
            ok = p is not None and 0 < mp < 1
        except (TypeError, ValueError):
            ok = False
        if not ok:
            why.append("INVALID_PRICE_OR_PROBABILITY")
        elif ev(mp, p) >= EV_DOUBT:
            why.append("EV_GE_10PCT")
        why += [n for n, s in (("DIRECTIONAL_STACK", st), ("SAME_SIDE_STACK", ss), ("DUPLICATE_IDENTITY", du)) if i in s]
        r["doubt_flags"] = ";".join(why)
        cnt.update(why or ["NONE"])
    with open(a.out, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]) if rows else ["doubt_flags"]); w.writeheader(); w.writerows(rows)
    print(json.dumps(dict(rows=len(rows), flags=dict(cnt), status="DIAGNOSTIC_NOT_ADOPTED_PAPER_0U",
                          note="stack flags are heuristics, not proof of correlation"), indent=1))
    return cnt


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    n = sub.add_parser("annotate"); n.add_argument("--card", required=True); n.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    annotate(a)


if __name__ == "__main__":
    main()
