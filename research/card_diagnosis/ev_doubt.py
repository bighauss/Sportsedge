"""EV-doubt flag for card rows (owner go #57, 2026-12-06: build + test spec only, NOT adopted). PAPER / 0u.

A diagnostic, never a model change: sportsedge_v5.py and its card output are untouched. A row is flagged
EV_DOUBT when its claimed edge is implausibly large against a ~4-7% DK margin. Fixed before any forward data:
  EV_GE_10PCT   model_p * decimal(price) - 1 >= 0.10  (recomputed from model_p and price; the card's `ev` is not trusted)
  DIRECTIONAL_STACK (reported, not part of the primary test): >= 2 rows in one game on the same direction
                (all "Under" or all "Over" picks), i.e. one opinion counted several times.

  annotate --card picks.csv --out flagged.csv     # LOCAL file (holds prices); prints counts only
"""
import argparse, collections, csv, json, re

EV_DOUBT = 0.10


def dec(american):
    a = float(american)
    return 1 + a / 100 if a > 0 else 1 + 100 / abs(a)


def ev(model_p, price):
    return float(model_p) * dec(price) - 1


def ev_doubt(row):
    return ev(row["model_p"], row["price"]) >= EV_DOUBT


def direction(pick):
    p = pick or ""
    return "UNDER" if re.search(r"\bUnder\b", p) else "OVER" if re.search(r"\bOver\b", p) else None


def stacks(rows, game_key="game"):
    """Indexes of rows in a same-game, same-direction group of size >= 2."""
    g = collections.defaultdict(list)
    for i, r in enumerate(rows):
        d = direction(r.get("pick"))
        if d:
            g[(r.get("sport"), r[game_key], d)].append(i)
    return {i for v in g.values() if len(v) >= 2 for i in v}


def annotate(a):
    with open(a.card, newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    st = stacks(rows)
    cnt = collections.Counter()
    for i, r in enumerate(rows):
        why = []
        try:
            if ev_doubt(r):
                why.append("EV_GE_10PCT")
        except (KeyError, TypeError, ValueError, ZeroDivisionError):
            why.append("UNPRICEABLE")
        if i in st:
            why.append("DIRECTIONAL_STACK")
        r["doubt_flags"] = ";".join(why)
        cnt.update(why or ["NONE"])
    with open(a.out, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]) if rows else ["doubt_flags"]); w.writeheader(); w.writerows(rows)
    print(json.dumps(dict(rows=len(rows), flags=dict(cnt), status="DIAGNOSTIC_NOT_ADOPTED_PAPER_0U"), indent=1))
    return cnt


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    n = sub.add_parser("annotate"); n.add_argument("--card", required=True); n.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    annotate(a)


if __name__ == "__main__":
    main()
