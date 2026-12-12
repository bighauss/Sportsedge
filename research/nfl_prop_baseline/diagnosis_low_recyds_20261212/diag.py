import sys, argparse, json, collections
N=sys.argv[1]; S=sys.argv[2]
sys.path.insert(0, N)
import os; os.chdir(S)
import n2_depth as N2, p1_reconstructed as R, p1r_b as RB
a = argparse.Namespace(stats_dir='nflstats', games='nflv/games.csv', inj_dir='nflinj', p1='p1src/props_model.py',
    pricer='p1src/empirical_ratio_pricer.py', depth='nflinj/depth_charts_2026.csv', players='snaps/players.csv',
    params_n1=N+'/results/n1_params_fit_2018_2024.json', params=N+'/results/n2_params_fit_2025.json')
P, Q, rows, H, U = N2.N1.setup(a)
pairs = R.train_pairs(P, H, rows)
t_r = Q.fit_table(pairs, train_seasons=list(R.TRAIN)); t_b = RB.table_b(Q, pairs, t_r)
out = {"train": list(R.TRAIN)}
for st in ("receiving_yards", "receptions"):
    out[st+"_bins"] = {k: (v["lo"], v["hi"], v["n"]) for k, v in t_b["stats"][st].items()}
# model vs empirical P(Y > L) by forecast decile within low-forecast rows
emp = {}
for st, L in (("receiving_yards", 6.5), ("receiving_yards", 9.5), ("receptions", 1.5)):
    rs = [(f, y) for f, y in pairs[st] if f and f > 0]
    for lo, hi in ((0, 5), (5, 10), (10, 15), (15, 25)):
        sub = [(f, y) for f, y in rs if lo <= f < hi]
        if not sub: continue
        e = sum(y > L for f, y in sub) / len(sub)
        m = sum(Q.price(t_b, st, f, L)["p_over"] for f, y in sub) / len(sub)
        emp[f"{st}>{L} f[{lo},{hi})"] = dict(n=len(sub), empirical=round(e, 4), model=round(m, 4))
out["calibration_train"] = emp
print(json.dumps(out, indent=1))
