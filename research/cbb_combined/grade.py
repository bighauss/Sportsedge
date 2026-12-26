"""Grade one enrolled shadow file (PAPER/0u). Writes a PRIVATE graded file and prints COUNTS ONLY (no peeking,
per PREREG_combined_forward.md). Usage: grade.py SHADOW_JSON FINALS_JSON GRADED_OUT
FINALS_JSON = CBBD /games capture (captured after the last tip) with id, status, homePoints, awayPoints."""
import json, os, sys
sh = json.load(open(sys.argv[1])); fin = {str(g["id"]): g for g in json.load(open(sys.argv[2]))}
out, census = [], {"graded": 0, "push": 0, "no_final": 0}
for r in sh["rows"]:
    g = fin.get(r["game_id"])
    if not g or g.get("status") != "final" or g.get("homePoints") is None:
        census["no_final"] += 1; continue
    hp, ap = g["homePoints"], g["awayPoints"]; mk, L = r["market"], r["line"]
    # Lazy per market: moneyline rows carry line=None, so the other formulas must not be evaluated.
    v = {"moneyline": lambda: hp - ap, "spread": lambda: hp - ap + L, "total": lambda: hp + ap - L,
         "tt_home": lambda: hp - L, "tt_away": lambda: ap - L}[mk]()
    if v == 0: census["push"] += 1; continue
    out.append(dict(r, y=int(v > 0), final=dict(home=hp, away=ap))); census["graded"] += 1
fd = os.open(sys.argv[3], os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
with os.fdopen(fd, "w") as f: json.dump(dict(meta=sh["meta"], census=census, rows=out), f, sort_keys=True)
print(json.dumps(dict(census, by_market={m: sum(1 for x in out if x["market"] == m) for m in sorted({x["market"] for x in out})})))
