"""Drop candidates the runner withheld (holds apply before LEAN-1, per PREREG_LEAN1 step 1)."""
import json, sys
cand, doc, out = sys.argv[1:4]
w = json.load(open(doc))["card"]["withheld"]
keys = {(g, s.split(": ")[0]) for g, s in w}
rows = json.load(open(cand))
keep = [r for r in rows if (r["game"], f"{r['market']} {r['pick']}") not in keys]
json.dump(keep, open(out, "w"), indent=1)
print(f"{len(rows)} candidates, {len(rows)-len(keep)} withheld by runner holds, {len(keep)} eligible")
