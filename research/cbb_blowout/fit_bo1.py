"""CBB-BO1: early-season non-conference blowout correction to Torvik projections (PAPER / 0u, research only).

Finding (5 seasons of Torvik super_sked pre-game projections vs finals, D1 only):
in Nov-Dec non-conference games with |projected margin| >= 15, the favourite beats Torvik's projected margin
by 4-9 points every season, and the total lands below the projection. Conference games show no such effect.

Rule (BO1), applied only to Nov-Dec non-conference games with |Torvik projected margin| >= CUT:
  favourite margin += DELTA;  total += TAU.  Every other game is unchanged.
DELTA and TAU are fitted on TRAIN seasons 2022-2025 (mean residual in the qualifying set); HOLD = season 2026
(2025-26). Season key = the spring year of the season, as in Torvik's file names.

Loader (v2, 2026-12-26): projections and finals from the frozen pre-game list via tvk_pregame.pregame. The v1
loader read cols 20/19 (tempo and a current-rating projection) and mapped {winner: col 28, loser: col 27},
which swaps the score whenever team A won (col 27 is A's score); its results file is kept unchanged.

  python3 -I fit_bo1.py OUT.json super_2022.csv super_2023.csv super_2024.csv super_2025.csv super_2026.csv
"""
import csv, hashlib, io, json, re, statistics as st, sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from tvk_pregame import LayoutError, pregame  # noqa: E402

CUT = 15.0
TRAIN, HOLD = (2022, 2023, 2024, 2025), (2026,)


def read_seasons(paths):
    """{season: bytes}, each file read once; load() parses and the output pins hash these same bytes."""
    return {int(re.search(r"(\d{4})", p.rsplit("/", 1)[-1]).group(1)): open(p, "rb").read() for p in paths}


def load(sked):
    """Games from super_sked bytes; one per source game (id, date, team pair). Exact duplicate rows collapse;
    a source game seen with different versions is dropped (HOLD) whatever the row order."""
    ver = {}
    for r in csv.reader(io.StringIO(sked.decode("utf-8"))):
        try:
            if r[2].startswith("D2"):
                continue
            g = pregame(r)
            if g is None:
                continue
            m, d, y = (int(x) for x in r[1].split("/"))
            _, _, pa, pb, _, ya, yb = g
            c1, c2 = re.split(r" (?:at|vs\.) ", r[2])
            g = dict(d=date(2000 + y, m, d), conf=c1 == c2, pm=pa - pb, pt=pa + pb, ym=ya - yb, yt=ya + yb)
            k = (r[0], r[1], r[8], r[14])
            ver[k] = g if ver.get(k, g) == g else None
        except LayoutError:
            raise
        except (ValueError, IndexError):
            continue
    return [g for g in ver.values() if g is not None]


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
    raw = read_seasons(paths)
    data = {y: load(b) for y, b in raw.items()}
    tr = [g for y in TRAIN for g in data[y]]
    f = fit(tr)
    res = dict(status="RESEARCH_ONLY_PAPER_0U_NOT_ADOPTED", torvik_loader="tvk_pregame.pregame (last-column pre-game list)", cut=CUT, train=TRAIN, hold=HOLD, fit=f,
               inputs={y: hashlib.sha256(b).hexdigest() for y, b in sorted(raw.items())},
               per_season={y: dict(fit(data[y]), **{"eval_with_train_fit": evaluate(data[y], f["delta"], f["tau"])})
                           for y in sorted(data)},
               conference_nov_dec_control={y: dict(n=len(c), fav_bias=round(st.mean((g["ym"] - g["pm"]) * fav(g) for g in c), 3) if c else None)
                                           for y in sorted(data) for c in [[g for g in data[y] if g["d"].month in (11, 12) and g["conf"] and abs(g["pm"]) >= CUT]]})
    json.dump(res, open(out, "w"), indent=1, default=str)
    print(json.dumps(res, indent=1, default=str))
