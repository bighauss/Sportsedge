import csv, ast, json, sys, collections
from datetime import datetime
espn = json.load(open(sys.argv[2])); byday = collections.defaultdict(list)
for g in espn["games"]: byday[g["date"]].append(g)
out, stats = [], collections.Counter()
for r in csv.reader(open(sys.argv[1])):
    try:
        pre = ast.literal_eval(r[54]); day = datetime.strptime(r[1], "%m/%d/%y").date().isoformat()
        pa, pb, sa, sb = float(pre[3]), float(pre[4]), float(pre[5]), float(pre[6])
    except Exception: stats["unparsed"] += 1; continue
    c = [g for g in byday.get(day, []) if {g["hs"], g["as_"]} == {sa, sb}]
    if len(c) != 1: stats["no_unique_match" if c else "no_match"] += 1; continue
    g = c[0]
    if g["hs"] == sa:  # torvik team a is ESPN home
        proj_home_margin = pa - pb; proj_total = pa + pb
    else:
        proj_home_margin = pb - pa; proj_total = pa + pb
    if g["gid"] in {x["gid"] for x in out[-200:]}: stats["dup"] += 1; continue
    out.append(dict(g, proj_home_margin=proj_home_margin, proj_total=proj_total)); stats["matched"] += 1
json.dump(out, open(sys.argv[3], "w")); print(dict(stats))
