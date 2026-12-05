"""Walk-forward over November 2026 to (1) freeze the dispersion PHI per stat and (2) check minutes/points MAE
against the naive season-average baseline. PAPER / 0u. Uses ONLY games dated <= 2026-11-29, i.e. before any
prop capture exists (first CBB prop capture: 2026-12-04). Each date D is projected from box rows dated < D.
"""
import argparse, json, sys
from datetime import date, timedelta
from pathlib import Path
from statistics import mean

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import engine as E  # noqa: E402

START, END = date(2026, 11, 15), date(2026, 11, 29)
COMBOS = [("points",), ("rebounds",), ("assists",), ("three_point_field_goals_made",), ("points", "rebounds"),
          ("points", "assists"), ("rebounds", "assists"), ("points", "rebounds", "assists")]


def run(box_path):
    box = pd.read_parquet(box_path)
    box = box[box.game_date <= END]
    res = []
    d = START
    while d <= END:
        h = E.history(box, d)
        lg = E.league_rates(h)
        today = box[box.game_date == d]
        for tid, g in today.groupby("team_id"):
            players, why = E.team_state(h, tid, lg)
            if why:
                continue
            ht = h[(h.team_id == tid) & (~h.did_not_play.astype(bool)) & (h.minutes > 0)]
            for r in g.itertuples():
                p = players.get(int(r.athlete_id))
                if not p or p["status"] != "OK":
                    continue
                hp = ht[ht.athlete_id == r.athlete_id]
                mins_played = 0.0 if r.did_not_play or pd.isna(r.minutes) else float(r.minutes)
                y = {s: (0.0 if pd.isna(getattr(r, s)) else float(getattr(r, s))) for s in E.BASE}
                base_mpg = hp.minutes.mean()
                res.append(dict(date=str(d), mins=mins_played, proj_min=p["minutes"], base_min=base_mpg,
                                y=y, mu=p["mean"], base={s: hp[s].mean() for s in E.BASE}))
        d += timedelta(days=1)
    phi, mae = {}, {}
    for c in COMBOS:
        key = "+".join(c)
        mu = [sum(x["mu"][s] for s in c) for x in res]
        y = [sum(x["y"][s] for s in c) for x in res]
        b = [sum(x["base"][s] for s in c) for x in res]
        phi[key] = round(sum((yy - m) ** 2 for yy, m in zip(y, mu)) / sum(mu), 3)
        mae[key] = dict(engine=round(mean(abs(yy - m) for yy, m in zip(y, mu)), 3),
                        season_avg_baseline=round(mean(abs(yy - m) for yy, m in zip(y, b)), 3))
    mae["minutes"] = dict(engine=round(mean(abs(x["mins"] - x["proj_min"]) for x in res), 3),
                          season_avg_baseline=round(mean(abs(x["mins"] - x["base_min"]) for x in res), 3))
    return dict(status="RESEARCH_ONLY_PAPER_0U", window=[str(START), str(END)], box_sha256=E.file_sha(box_path),
                n_player_games=len(res), phi=phi, mae=mae)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--box", required=True); ap.add_argument("--out", required=True)
    a = ap.parse_args()
    r = run(a.box)
    Path(a.out).write_text(json.dumps(r, indent=1) + "\n")
    print(json.dumps(r, indent=1))
