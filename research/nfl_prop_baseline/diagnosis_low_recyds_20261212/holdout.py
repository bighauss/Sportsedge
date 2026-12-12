import sys, argparse, json, math
N=sys.argv[1]; S=sys.argv[2]; sys.path.insert(0, N)
import os; os.chdir(S)
import n2_depth as N2, p1_reconstructed as R
a = argparse.Namespace(stats_dir='nflstats', games='nflv/games.csv', inj_dir='nflinj', p1='p1src/props_model.py',
    pricer='p1src/empirical_ratio_pricer.py', depth='nflinj/depth_charts_2026.csv', players='snaps/players.csv',
    params_n1=N+'/results/n1_params_fit_2018_2024.json', params=N+'/results/n2_params_fit_2025.json')
P, Q, rows, H, U = N2.N1.setup(a)
tr = R.train_pairs(P, H, rows)
R.TRAIN = range(2023, 2025); ho = R.train_pairs(P, H, rows)
EDGES_B = (0, 2.5, 5, 7.5, 10, 15, 25, 50, 100, 200, 1e9)   # fixed before scoring holdout
tA = Q.fit_table({"receiving_yards": tr["receiving_yards"]}, train_seasons=list(range(2018, 2023)))
tB = Q.fit_table({"receiving_yards": tr["receiving_yards"]}, edges=EDGES_B, train_seasons=list(range(2018, 2023)))
res = {}
for L in (4.5, 6.5, 9.5, 12.5, 14.5):
    sub = [(f, y) for f, y in ho["receiving_yards"] if f and 2.5 <= f < 15]
    s = {}
    for nm, t in (("frozen", tA), ("challenger_finebins", tB)):
        bs = ll = 0.0
        for f, y in sub:
            p = min(max(Q.price(t, "receiving_yards", f, L)["p_over"], 1e-4), 1 - 1e-4); o = y > L
            bs += (p - o) ** 2; ll -= math.log(p if o else 1 - p)
        s[nm] = dict(brier=round(bs / len(sub), 4), logloss=round(ll / len(sub), 4))
    s["n"] = len(sub); s["base_rate"] = round(sum(y > L for f, y in sub) / len(sub), 4); res[str(L)] = s
print(json.dumps({"holdout_seasons": [2023, 2024], "forecast_range": "[2.5,15)", "results": res}, indent=1))
