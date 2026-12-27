"""Drop candidates the runner withheld (holds apply before LEAN-1, per PREREG_LEAN1 step 1).
A withheld entry is (game, "<market> <pick>: <reason>") (CFB run-it card.withheld) or {"row": {...}, "reason": ...}
(NFL runit experimental_card.json top-level withheld). A tuple entry holds the row whose "<market> <pick>" is that
text's prefix before ": ", so a ':' inside the market or pick (e.g. "Prop Receptions: X") does not cut the key short;
a dict entry holds its own row (side from "pick", else the NFL runner's "selection"). Game-level holds (no
market/pick prefix) match no row. Names compared with every_market._key (spacing, NFKC). Any other entry or
document shape raises (fail closed)."""
import json, sys
from every_market import _key


def withheld_of(doc):
    w = doc["card"].get("withheld") if isinstance(doc.get("card"), dict) else doc.get("withheld")
    if not isinstance(w, list):
        raise ValueError("NO_WITHHELD_LIST")
    return w


def _entry(w):
    if isinstance(w, dict) and isinstance(w.get("row"), dict):
        r = w["row"]
        side = r.get("pick", r.get("selection"))   # NFL runner rows name the side "selection"
        if isinstance(r.get("game"), str) and isinstance(r.get("market"), str) and isinstance(side, str):
            return r["game"], f"{r['market']} {side}"
    if isinstance(w, (list, tuple)) and len(w) == 2 and all(isinstance(x, str) for x in w):
        return w[0], w[1]
    raise ValueError(f"BAD_WITHHELD_ENTRY {w!r}")


def drop_held(rows, withheld):
    held = {}
    for w in withheld:
        g, s = _entry(w)
        held.setdefault(_key(g), []).append(_key(s))
    def is_held(r):
        k = _key(f"{r['market']} {r['pick']}")
        return any(s == k or s.startswith(k + ": ") for s in held.get(_key(r["game"]), ()))
    return [r for r in rows if not is_held(r)]


if __name__ == "__main__":
    cand, doc, out = sys.argv[1:4]
    rows = json.load(open(cand))
    keep = drop_held(rows, withheld_of(json.load(open(doc))))
    json.dump(keep, open(out, "w"), indent=1)
    print(f"{len(rows)} candidates, {len(rows)-len(keep)} withheld by runner holds, {len(keep)} eligible")
