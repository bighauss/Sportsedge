"""QBR-17 screen exactly as preregistered (PREREG_qb_regime.md). Public nflverse games.csv input.
Usage: python3 research/nfl_qb_regime/screen.py games.csv STAGE   (STAGE = 1 or 2)"""
import datetime as dt, random, statistics as st, sys
from collections import Counter, defaultdict, deque
import numpy as np
sys.path.insert(0, "models/nfl/game_model_r2"); sys.path.insert(0, "models/nfl")
import nfl_game_model as G
from runit_nfl import R2_CFG


def qb_alt_flags(games, window=17, min_games=8):
    hist = defaultdict(lambda: deque(maxlen=window))
    for g in games:
        for side in ("home", "away"):
            h = hist[g[side + "_team"]]
            modal = Counter(h).most_common(1)[0][0] if len(h) >= min_games else None
            g[side + "_qb_alt"] = int(modal is not None and g[side + "_qb_id"] != modal)
        for side in ("home", "away"):
            hist[g[side + "_team"]].append(g[side + "_qb_id"])
    return games


class QBR17(G.Model):
    def _feats(self, g, side, teams):
        x = super()._feats(g, side, teams)
        opp = "away" if side == "home" else "home"
        return np.concatenate([x, [g[side + "_qb_alt"], g[opp + "_qb_alt"]]])


def main(path, stage):
    games = G.load(path)
    games.sort(key=lambda g: (g["gameday"], g.get("gametime", ""), g["home_team"]))
    G.qb_change_flags(games); qb_alt_flags(games)
    for g in games:
        g["day"] = dt.date.fromisoformat(g["gameday"]).toordinal()
    seasons = (2023, 2025) if stage == 1 else (2026, 2026)
    stop = dt.date(2026, 12, 19).toordinal()
    weeks = sorted({(g["season"], g["week"]) for g in games if seasons[0] <= g["season"] <= seasons[1] and g["day"] < stop})
    res, coefs = [], []
    for s, wk in weeks:
        slate = [g for g in games if g["season"] == s and g["week"] == wk]
        first = min(g["day"] for g in slate)
        train = [g for g in games if g["day"] < first and g["season"] >= s - 3]
        a = G.Model(R2_CFG).fit(train, first); b = QBR17(R2_CFG).fit(train, first)
        coefs.append(b.beta[-2:])
        for g in slate:
            pa, pb = a.project(g), b.project(g)
            if pa is None or pb is None: continue
            m = g["home_score"] - g["away_score"]
            res.append(((s, wk), m, pa["margin"], pb["margin"], g["spread_line"], g["home_qb_alt"] or g["away_qb_alt"]))
    d = defaultdict(list)
    for k, m, ra, rb, _, _ in res: d[k].append(abs(m - ra) - abs(m - rb))
    keys = sorted(d); rnd = random.Random(20261219)
    boots = sorted(st.mean([v for k in rnd.choices(keys, k=len(keys)) for v in d[k]]) for _ in range(2000))
    gain = st.mean(v for vs in d.values() for v in vs)
    alt = [abs(m - ra) - abs(m - rb) for _, m, ra, rb, _, f in res if f]
    mk = [(m, sl) for _, m, _, _, sl, _ in res if sl is not None]
    print(f"STAGE {stage}: {len(res)} games, {len(keys)} weeks; qb_alt games {len(alt)}")
    print(f"mean fitted qb_alt coef (own, opp): {np.mean([c[0] for c in coefs]):+.2f}, {np.mean([c[1] for c in coefs]):+.2f}")
    print(f"MAE R2 {st.mean(abs(m - ra) for _, m, ra, _, _, _ in res):.3f} | QBR17 {st.mean(abs(m - rb) for _, m, _, rb, _, _ in res):.3f}"
          f" | closing spread {st.mean(abs(m - sl) for m, sl in mk):.3f} (n {len(mk)})")
    print(f"paired gain (R2 - QBR17) {gain:+.4f}  95% week-clustered CI [{boots[49]:+.4f}, {boots[1949]:+.4f}]"
          f" | on qb_alt games {st.mean(alt) if alt else float('nan'):+.3f}")
    print("RESULT", "PASS" if gain > 0 and boots[49] > 0 else "FAIL")


if __name__ == "__main__":
    main(sys.argv[1], int(sys.argv[2]))
