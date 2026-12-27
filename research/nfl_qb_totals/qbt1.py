"""QBT-1 (PREREG_qbt1.md). Usage: python qbt1.py games.csv"""
import hashlib, json, pathlib, sys
import numpy as np
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "models/nfl/game_model_r2"))
import nfl_game_model as G

CFG = {"use_qb": True, "use_rest": True, "use_weather": True, "half_life_days": 120, "ridge": 8}
DATA_SHA = "fc6adf31acabfc0f8628d2bb572329486a5c981a35701dedf72983bb3b9c9a89"


def slope(x, y, cluster):
    """OLS slope with intercept; cluster-robust (CR1) standard error."""
    x, y = np.asarray(x, float), np.asarray(y, float)
    X = np.column_stack([np.ones(len(x)), x])
    inv = np.linalg.inv(X.T @ X)
    b = inv @ X.T @ y
    e = y - X @ b
    groups = {}
    for i, c in enumerate(cluster):
        groups.setdefault(c, []).append(i)
    meat = np.zeros((2, 2))
    for idx in groups.values():
        s = X[idx].T @ e[idx]
        meat += np.outer(s, s)
    n, m = len(x), len(groups)
    se = float(np.sqrt((inv @ meat @ inv)[1, 1] * m / (m - 1) * (n - 1) / (n - 2)))
    return {"n": n, "weeks": m, "slope": round(float(b[1]), 4), "intercept": round(float(b[0]), 4),
            "se": round(se, 4), "ci95": [round(float(b[1]) - 1.96 * se, 4), round(float(b[1]) + 1.96 * se, 4)]}


def decide(ci):
    lo, hi = ci
    if lo > 0:
        return "FORWARD_TEST"
    return "CLOSED" if hi < 0.30 else "INCONCLUSIVE"


def main(path):
    sha = hashlib.sha256(open(path, "rb").read()).hexdigest()
    if sha != DATA_SHA:
        raise SystemExit("data hash mismatch: " + sha)
    pairs = G.walk_forward(G.qb_change_flags(G.load(path)), CFG, 2018, 2026)
    rows = [(g, p) for g, p in pairs if g["total_line"] is not None]
    qb = lambda g: g["home_qb_new"] + g["away_qb_new"] >= 1

    def total(sel):
        return slope([p["total"] - g["total_line"] for g, p in sel],
                     [g["home_score"] + g["away_score"] - g["total_line"] for g, p in sel],
                     [(g["season"], g["week"]) for g, p in sel])

    def margin(sel):
        sel = [(g, p) for g, p in sel if g["spread_line"] is not None]
        return slope([p["margin"] - g["spread_line"] for g, p in sel],
                     [g["home_score"] - g["away_score"] - g["spread_line"] for g, p in sel],
                     [(g["season"], g["week"]) for g, p in sel])

    q = [r for r in rows if qb(r[0])]
    out = {"data_sha256": sha, "primary_total_qb_change": total(q)}
    out["decision"] = decide(out["primary_total_qb_change"]["ci95"])
    out["descriptive"] = {
        "total_no_qb_change": total([r for r in rows if not qb(r[0])]), "spread_qb_change": margin(q),
        **{f"total_qb_change_{a}_{b}": total([r for r in q if a <= r[0]["season"] <= b])
           for a, b in ((2018, 2020), (2021, 2025), (2026, 2026))}}
    return out


if __name__ == "__main__":
    print(json.dumps(main(sys.argv[1]), indent=1))
