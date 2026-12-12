import csv, ast, math, statistics as st, sys
rows = list(csv.reader(open(sys.argv[1])))
out = []
for r in rows:
    try:
        if r[2].startswith('D2') or not r[19] or not r[27]: continue
        lst = ast.literal_eval(r[50]); mins = float(lst[1])
        a, b = r[8], r[14]; pa, pb = float(r[20]), float(r[19])
        win, lose = r[29], r[30]; sw, sl = float(r[28]), float(r[27])
        sc = {win: sw, lose: sl}
        if set(sc) != {a, b}: continue
        out.append((pa, pb, sc[a], sc[b], mins))
    except Exception: pass
n = len(out); print("D1 games with projection+final:", n)
def sd(x): return st.pstdev(x)
ra = [x[2]-x[0] for x in out]; rb = [x[3]-x[1] for x in out]
rt = [a+b for a, b in zip(ra, rb)]
print("mean total residual (all) %.2f" % st.mean(rt))
reg = [x for x in out if x[4] == 200]; ot = [x for x in out if x[4] > 200]
print("P(OT) %.4f  n_ot %d" % (len(ot)/n, len(ot)))
rr = lambda g: [x[2]+x[3]-x[0]-x[1] for x in g]
print("mean total resid regulation %.2f, OT games %.2f" % (st.mean(rr(reg)), st.mean(rr(ot))))
print("SD total resid all %.3f, regulation-only %.3f" % (sd(rt), sd(rr(reg))))
team = ra + rb
print("SD team resid %.3f; corr(ra,rb) %.3f" % (sd(team), st.correlation(ra, rb)))
print("team/total SD ratio %.4f (frozen config assumes %.4f)" % (sd(team)/sd(rt), 1/math.sqrt(2)))
# by |projected margin| bucket: P(OT)
for lo, hi in ((0, 3), (3, 6), (6, 10), (10, 99)):
    g = [x for x in out if lo <= abs(x[0]-x[1]) < hi]
    print("|proj margin| [%d,%d): n %d P(OT) %.3f" % (lo, hi, len(g), sum(x[4] > 200 for x in g)/len(g)))
