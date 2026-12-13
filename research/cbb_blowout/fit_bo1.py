"""CBB-BO1: early-season non-conference blowout correction to Torvik projections (PAPER / 0u, research only).

Finding (5 seasons of Torvik super_sked pre-game projections vs finals, D1 only):
in Nov-Dec non-conference games with |projected margin| >= 15, the favourite beats Torvik's projected margin
by 4-9 points every season, and the total lands below the projection. Conference games show no such effect.

Rule (BO1), applied only to Nov-Dec non-conference games with |Torvik projected margin| >= CUT:
  favourite margin += DELTA;  total += TAU.  Every other game is unchanged.
DELTA and TAU are fitted on TRAIN seasons 2022-2025 (mean residual in the qualifying set); HOLD = season 2026
(2025-26). Season key = the spring year of the season, as in Torvik's file names.

  python3 -I fit_bo1.py OUT.json super_2022.csv super_2023.csv super_2024.csv super_2025.csv super_2026.csv
"""
import csv, hashlib, json, re, statistics as st, sys
from datetime import date

CUT = 15.0
TRAIN, HOLD = (2022, 2023, 2024, 2025), (2026,)


def load(path):
    rows = []
    for r in csv.reader(open(path)):
        try:
            if r[2].startswith("D2") or not r[19] or not r[20] or not r[27]:
                continue
            m, d, y = (int(x) for x in r[1].split("/"))
            a, b = r[8], r[14]
            pa, pb = float(r[20]), float(r[19])
            sc = {r[29]: float(r[28]), r[30]: float(r[27])}
            if set(sc) != {a, b}:
                continue
            c1, c2 = re.split(r" (?:at|vs\.) ", r[2])
            rows.append(dict(d=date(2000 + y, m, d), conf=c1 == c2, pm=pa - pb, pt=pa + pb,
                             ym=sc[a] - sc[b], yt=sc[a] + sc[b]))
        except (ValueError, IndexError):
            continue
    return rows


def qualifies(g, cut=CUT):
    return g["d"].month in (11, 12) and not g["conf"] and abs(g["pm"]) >= cut


def fav(g):
    return 1.0 if g["pm"] > 0 else -1.0


def fit(rows):
    q = [g for g in rows if qualifies(g)]
    return dict(n=len(q), delta=round(st.mean((g["ym"] - g["pm"]) * fav(g) for g in q), 3),
                tau=round(st.mean(g["yt"] - g["pt"] for g in q), 3))


def corrected(g, delta, tau):
    if not qualifies(g):
        return g["pm"], g["pt"]
    return g["pm"] + delta * fav(g), g["pt"] + tau


def evaluate(rows, delta, tau):
    q = [g for g in rows if qualifies(g)]
    rm = lambda f: round(st.mean(f(g) ** 2 for g in q) ** .5, 3)
    return dict(n=len(q),
                margin_rmse_raw=rm(lambda g: g["ym"] - g["pm"]),
                margin_rmse_bo1=rm(lambda g: g["ym"] - corrected(g, delta, tau)[0]),
                total_rmse_raw=rm(lambda g: g["yt"] - g["pt"]),
                total_rmse_bo1=rm(lambda g: g["yt"] - corrected(g, delta, tau)[1]),
                fav_bias_raw=round(st.mean((g["ym"] - g["pm"]) * fav(g) for g in q), 3),
                total_bias_raw=round(st.mean(g["yt"] - g["pt"] for g in q), 3))


if __name__ == "__main__":
    out, paths = sys.argv[1], sys.argv[2:]
    seasons = {int(re.search(r"(\d{4})", p.rsplit("/", 1)[-1]).group(1)): p for p in paths}
    data = {y: load(p) for y, p in seasons.items()}
    tr = [g for y in TRAIN for g in data[y]]
    f = fit(tr)
    res = dict(status="RESEARCH_ONLY_PAPER_0U_NOT_ADOPTED", cut=CUT, train=TRAIN, hold=HOLD, fit=f,
               inputs={y: hashlib.sha256(open(p, "rb").read()).hexdigest() for y, p in sorted(seasons.items())},
               per_season={y: dict(fit(data[y]), **{"eval_with_train_fit": evaluate(data[y], f["delta"], f["tau"])})
                           for y in sorted(data)},
               conference_nov_dec_control={y: dict(n=len(c), fav_bias=round(st.mean((g["ym"] - g["pm"]) * fav(g) for g in c), 3) if c else None)
                                           for y in sorted(data) for c in [[g for g in data[y] if g["d"].month in (11, 12) and g["conf"] and abs(g["pm"]) >= CUT]]})
    json.dump(res, open(out, "w"), indent=1, default=str)
    print(json.dumps(res, indent=1, default=str))
