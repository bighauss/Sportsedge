"""Drop candidates the runner withheld (holds apply before LEAN-1, per PREREG_LEAN1 step 1).
A withheld entry is (game, "<market> <pick>: <reason>"); it holds the row whose "<market> <pick>" is that text's
prefix before ": ", so a ':' inside the market or pick (e.g. "Prop Receptions: X") no longer cuts the key short.
Game-level holds (no market/pick prefix) match no row. Names compared with every_market._key (spacing, NFKC)."""
import json, sys
from every_market import _key


def drop_held(rows, withheld):
    held = {}
    for g, s in withheld:
        held.setdefault(_key(g), []).append(_key(s))
    def is_held(r):
        k = _key(f"{r['market']} {r['pick']}")
        return any(s == k or s.startswith(k + ": ") for s in held.get(_key(r["game"]), ()))
    return [r for r in rows if not is_held(r)]


if __name__ == "__main__":
    cand, doc, out = sys.argv[1:4]
    rows = json.load(open(cand))
    keep = drop_held(rows, json.load(open(doc))["card"]["withheld"])
    json.dump(keep, open(out, "w"), indent=1)
    print(f"{len(rows)} candidates, {len(rows)-len(keep)} withheld by runner holds, {len(keep)} eligible")
