"""DOME ablation exactly as preregistered (PREREG_dome.md). Usage: screen.py games.csv STAGE(1|2)"""
import datetime as dt, random, statistics as st, sys
from collections import defaultdict
import numpy as np
sys.path.insert(0, "models/nfl/game_model_r2"); sys.path.insert(0, "models/nfl")
import nfl_game_model as G
from runit_nfl import R2_CFG


class Dome(G.Model):
    def _feats(self, g, side, teams):
        return np.concatenate([super()._feats(g, side, teams), [1.0 if g["indoor"] else 0.0]])


def main(path, stage):
    games = G.load(path)
    games.sort(key=lambda g: (g["gameday"], g.get("gametime", ""), g["home_team"]))
    G.qb_change_flags(games)
    for g in games: g["day"] = dt.date.fromisoformat(g["gameday"]).toordinal()
    seasons = (2023, 2025) if stage == 1 else (2026, 2026)
    stop = dt.date(2026, 12, 19).toordinal()
    weeks = sorted({(g["season"], g["week"]) for g in games if seasons[0] <= g["season"] <= seasons[1] and g["day"] < stop})
    res, coef = [], []
    for s, wk in weeks:
        slate = [g for g in games if g["season"] == s and g["week"] == wk]
        first = min(g["day"] for g in slate)
        train = [g for g in games if g["day"] < first and g["season"] >= s - 3]
        a, b = G.Model(R2_CFG).fit(train, first), Dome(R2_CFG).fit(train, first)
        coef.append(b.beta[-1])
        for g in slate:
            pa, pb = a.project(g), b.project(g)
            if pa and pb:
                res.append(((s, wk), g["home_score"] + g["away_score"], g["home_score"] - g["away_score"], pa, pb, g["total_line"], g["indoor"]))
    d = defaultdict(list)
    for k, T, _, pa, pb, _, _ in res: d[k].append(abs(T - pa["total"]) - abs(T - pb["total"]))
    keys = sorted(d); rnd = random.Random(20261219)
    boots = sorted(st.mean([v for k in rnd.choices(keys, k=len(keys)) for v in d[k]]) for _ in range(2000))
    gain = st.mean(v for vs in d.values() for v in vs)
    ind = [abs(T - pa["total"]) - abs(T - pb["total"]) for _, T, _, pa, pb, _, i in res if i]
    print(f"STAGE {stage}: {len(res)} games / {len(keys)} weeks; indoor {len(ind)}; mean dome coef per team score {np.mean(coef):+.2f} pts")
    print(f"total MAE A {st.mean(abs(T - pa['total']) for _, T, _, pa, _, _, _ in res):.3f} B {st.mean(abs(T - pb['total']) for _, T, _, _, pb, _, _ in res):.3f}"
          f" closing {st.mean(abs(T - tl) for _, T, _, _, _, tl, _ in res if tl):.3f} | margin MAE A {st.mean(abs(M - pa['margin']) for _, _, M, pa, _, _, _ in res):.3f}"
          f" B {st.mean(abs(M - pb['margin']) for _, _, M, _, pb, _, _ in res):.3f}")
    print(f"paired total gain {gain:+.4f}  95% CI [{boots[49]:+.4f}, {boots[1949]:+.4f}] | indoor-only {st.mean(ind):+.4f}")
    print("RESULT", "PASS" if gain > 0 and boots[49] > 0 else "FAIL")


if __name__ == "__main__":
    main(sys.argv[1], int(sys.argv[2]))
