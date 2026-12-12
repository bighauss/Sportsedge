"""CBB scheme-matchup design screen (PAPER/0u). Point-in-time team profiles from Torvik per-game boxes;
tests whether offence-x-defence style interactions explain Torvik pregame residuals. Usage:
python scheme_screen.py 2026_super_sked.csv   (needs numpy)"""
import ast, csv, sys, collections
from datetime import datetime
import numpy as np
K = ["fgm","fga","p3m","p3a","ftm","fta","orb","drb","trb","ast","stl","blk","tov","pf","pts"]
MIN_GAMES = 5

def load(path):
    games = []
    for r in csv.reader(open(path)):
        try:
            if r[2].startswith("D2"): continue
            b = ast.literal_eval(r[50]); pre = ast.literal_eval(r[54])
            day = datetime.strptime(r[1], "%m/%d/%y").date().isoformat()
            a = dict(zip(K, map(float, b[4:19]))); h = dict(zip(K, map(float, b[19:34]))); poss = float(b[34])
            games.append(dict(day=day, A=b[2], B=b[3], a=a, b=h, poss=poss, pa=float(pre[3]), pb=float(pre[4])))
        except Exception: pass
    return sorted(games, key=lambda g: g["day"])

def profile(acc):
    o, d, n = acc["o"], acc["d"], acc["n"]
    return {"p3ar": o["p3a"]/o["fga"], "orb": o["orb"]/(o["orb"]+d["drb"]), "tov": o["tov"]/acc["poss"],
            "ftr": o["fta"]/o["fga"], "p3ar_d": d["p3a"]/d["fga"], "orb_d": d["orb"]/(d["orb"]+o["drb"]),
            "tov_d": d["tov"]/acc["poss"], "ftr_d": d["fta"]/d["fga"], "pace": acc["poss"]/n}

def rows(games):
    acc = collections.defaultdict(lambda: {"o": collections.Counter(), "d": collections.Counter(), "poss": 0.0, "n": 0})
    out, day, pending = [], None, []
    def flush():
        for g in pending:
            for t, o, d in ((g["A"], g["a"], g["b"]), (g["B"], g["b"], g["a"])):
                acc[t]["o"].update(o); acc[t]["d"].update(d); acc[t]["poss"] += g["poss"]; acc[t]["n"] += 1
        pending.clear()
    for g in games:
        if g["day"] != day: flush(); day = g["day"]          # profiles use strictly earlier dates only
        if acc[g["A"]]["n"] >= MIN_GAMES and acc[g["B"]]["n"] >= MIN_GAMES:
            out.append((g, profile(acc[g["A"]]), profile(acc[g["B"]])))
        pending.append(g)
    return out

def design(R):
    lg = {k: np.mean([p[k] for _, p, _ in R] + [q[k] for _, _, q in R]) for k in R[0][1]}
    Xm, Xt, ym, yt, days = [], [], [], [], []
    for g, A, B in R:
        dev = lambda P, k: P[k] - lg[k]
        im = [dev(A, k)*dev(B, k+"_d") - dev(B, k)*dev(A, k+"_d") for k in ("p3ar", "orb", "tov", "ftr")]
        it = [dev(A, k)*dev(B, k+"_d") + dev(B, k)*dev(A, k+"_d") for k in ("p3ar", "orb", "tov", "ftr")]
        it.append(abs(A["pace"] - B["pace"]))
        Xm.append(im); Xt.append(it); days.append(g["day"])
        ym.append((g["a"]["pts"]-g["b"]["pts"]) - (g["pa"]-g["pb"])); yt.append((g["a"]["pts"]+g["b"]["pts"]) - (g["pa"]+g["pb"]))
    return np.array(Xm), np.array(Xt), np.array(ym), np.array(yt), np.array(days)

def screen(X, y, days, names, label, cut="2026-02-01", intercept=False):
    tr, te = days < cut, days >= cut
    Z = (X - X[tr].mean(0)) / X[tr].std(0)
    if intercept: Z = np.column_stack([Z, np.ones(len(Z))]); names = names + ["const"]
    b, *_ = np.linalg.lstsq(Z[tr], y[tr], rcond=None); r = y[tr] - Z[tr]@b
    se = np.sqrt(np.diag(r@r/(tr.sum()-Z.shape[1]) * np.linalg.inv(Z[tr].T@Z[tr])))
    base = y[te] - (b[-1] if intercept else 0)
    print(f"\n{label}: train {tr.sum()} test {te.sum()}")
    for n, c, e in zip(names, b, se): print(f"  {n:12s} coef/sd {c:+.3f} se {e:.3f} t {c/e:+.2f}")
    rr = y[te] - Z[te]@b
    print(f"  test MSE baseline {base@base/te.sum():.3f}  with matchups {rr@rr/te.sum():.3f}")

if __name__ == "__main__":
    R = rows(load(sys.argv[1])); Xm, Xt, ym, yt, days = design(R)
    print("games with both profiles (>= %d prior games):" % MIN_GAMES, len(R))
    screen(Xm, ym, days, ["3PAr", "ORB", "TOV", "FTr"], "MARGIN residual ~ antisymmetric style interactions")
    screen(Xt, yt, days, ["3PAr", "ORB", "TOV", "FTr", "pace_gap"], "TOTAL residual ~ symmetric interactions + pace gap", intercept=True)
