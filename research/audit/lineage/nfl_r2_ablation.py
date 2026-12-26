"""Paired ablation of NFL R2 active features (PAPER/0u, diagnostic). Point-in-time: weekly refits on games
before each slate (R2 uses only prior results + game-day context). Weather = nflverse game wind/temp (observed
conditions, a proxy for a pre-game forecast; stated caveat). Seasons 2023-2026 to Dec 19. Usage: nfl_r2_ablation.py games.csv"""
import datetime as dt, json, random, statistics as st, sys
from collections import defaultdict
sys.path.insert(0, "models/nfl/game_model_r2"); sys.path.insert(0, "models/nfl")
import nfl_game_model as G
from runit_nfl import R2_CFG
class NoHome(G.Model):
    def _feats(self, g, side, teams):
        x = super()._feats(g, side, teams); x[2 * len(teams)] = 0.0; return x
games = G.load(sys.argv[1]); games.sort(key=lambda g: (g["gameday"], g.get("gametime", ""), g["home_team"])); G.qb_change_flags(games)
for g in games: g["day"] = dt.date.fromisoformat(g["gameday"]).toordinal()
stop = dt.date(2026, 12, 19).toordinal()
weeks = sorted({(g["season"], g["week"]) for g in games if 2023 <= g["season"] <= 2026 and g["day"] < stop})
ARMS = {"FULL": lambda: G.Model(R2_CFG), "NO_QB": lambda: G.Model({**R2_CFG, "use_qb": False}), "NO_REST": lambda: G.Model({**R2_CFG, "use_rest": False}),
        "NO_WEATHER": lambda: G.Model({**R2_CFG, "use_weather": False}), "NO_HOME": lambda: NoHome(R2_CFG)}
res = []; coefs = defaultdict(list)
for s, wk in weeks:
    slate = [g for g in games if g["season"] == s and g["week"] == wk]; first = min(g["day"] for g in slate)
    train = [g for g in games if g["day"] < first and g["season"] >= s - 3]
    ms = {k: f().fit(train, first) for k, f in ARMS.items()}
    coefs["FULL"].append(list(ms["FULL"].beta[-6:]))
    for g in slate:
        pr = {k: m.project(g) for k, m in ms.items()}
        if not all(pr.values()) or g.get("home_score") is None: continue
        res.append(dict(k=(s, wk), T=g["home_score"] + g["away_score"], M=g["home_score"] - g["away_score"], pr=pr,
                        windy=(not g["indoor"] and g["wind"] is not None and g["wind"] > 10), cold=(not g["indoor"] and g["temp"] is not None and g["temp"] < 40),
                        qb=bool(g["home_qb_new"] or g["away_qb_new"])))
def ci(rs, f):
    d = defaultdict(list)
    for r in rs: d[r["k"]].append(f(r))
    ks = sorted(d); rnd = random.Random(20261219); bs = []
    for _ in range(2000):
        x = [v for k in rnd.choices(ks, k=len(ks)) for v in d[k]]; bs.append(st.mean(x))
    bs.sort(); return dict(n=len(rs), gain=round(st.mean(f(r) for r in rs), 4), ci=[round(bs[49], 4), round(bs[1949], 4)])
out = dict(n=len(res), weeks=len(weeks), mean_coef_last6_FULL=[round(sum(c[i] for c in coefs["FULL"]) / len(coefs["FULL"]), 3) for i in range(6)],
           coef_order=["home(±0.5)", "own_qb_new", "opp_qb_new", "rest_diff/7", "wind>10 /10", "cold<40 /20"],
           mae={k: dict(margin=round(st.mean(abs(r["M"] - r["pr"][k]["margin"]) for r in res), 3), total=round(st.mean(abs(r["T"] - r["pr"][k]["total"]) for r in res), 3)) for k in ARMS})
for k in ("NO_QB", "NO_REST", "NO_WEATHER", "NO_HOME"):
    out[f"FULL_vs_{k}"] = dict(margin=ci(res, lambda r, k=k: abs(r["M"] - r["pr"][k]["margin"]) - abs(r["M"] - r["pr"]["FULL"]["margin"])),
                                total=ci(res, lambda r, k=k: abs(r["T"] - r["pr"][k]["total"]) - abs(r["T"] - r["pr"]["FULL"]["total"])))
sub = lambda f: [r for r in res if f(r)]
out["weather_subsets"] = dict(windy_total=ci(sub(lambda r: r["windy"]), lambda r: abs(r["T"] - r["pr"]["NO_WEATHER"]["total"]) - abs(r["T"] - r["pr"]["FULL"]["total"])),
                              cold_total=ci(sub(lambda r: r["cold"]), lambda r: abs(r["T"] - r["pr"]["NO_WEATHER"]["total"]) - abs(r["T"] - r["pr"]["FULL"]["total"])))
out["qb_subset_margin"] = ci(sub(lambda r: r["qb"]), lambda r: abs(r["M"] - r["pr"]["NO_QB"]["margin"]) - abs(r["M"] - r["pr"]["FULL"]["margin"]))
print(json.dumps(out, indent=1))
