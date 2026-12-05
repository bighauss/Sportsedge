"""Development grid (Nov 15-29 2026 only, before any prop capture) used to choose W_LAST5 / K_MIN / minutes
normalisation. 18 variants, minutes and per-stat MAE. PAPER / 0u. The chosen variant is frozen in engine.py."""
import argparse, itertools, json, sys
from datetime import date, timedelta
from pathlib import Path
from statistics import mean
import pandas as pd
sys.path.insert(0, str(Path(__file__).resolve().parent))
import engine as E
ap = argparse.ArgumentParser(); ap.add_argument("--box", required=True); ap.add_argument("--out", required=True)
A = ap.parse_args()
box = pd.read_parquet(A.box)
box = box[box.game_date <= date(2026,11,29)]
box['played'] = (~box.did_not_play.astype(bool)) & (box.minutes > 0)
recs = []
d = date(2026,11,15)
while d <= date(2026,11,29):
    h = box[box.game_date < d]; lg = E.league_rates(h)
    for tid, g in box[box.game_date == d].groupby('team_id'):
        t = h[h.team_id == tid]
        if t.empty: continue
        last = t.sort_values('game_date_time').game_id.iloc[-1]
        avail = set(t[(t.game_id == last) & t.played].athlete_id)
        roster = []
        for aid, pg in t[t.played].sort_values('game_date_time').groupby('athlete_id'):
            if len(pg) < E.MIN_GAMES or aid not in avail: continue
            roster.append(dict(aid=aid, l5=pg.minutes.tail(5).mean(), sm=pg.minutes.mean(), msum=pg.minutes.sum(),
                               ssum={s: pg[s].sum() for s in E.BASE}))
        if not roster: continue
        act = {r.athlete_id: r for r in g.itertuples()}
        recs.append(dict(roster=roster, lg=lg, act=act))
    d += timedelta(days=1)
def ev(w, k, norm):
    err = {s: [] for s in E.BASE + ('minutes',)}
    for R in recs:
        m = {p['aid']: w*p['l5'] + (1-w)*p['sm'] for p in R['roster']}
        if norm:
            tot = sum(m.values()); m = {a: v*200/tot for a, v in m.items()}
        for p in R['roster']:
            a = R['act'].get(p['aid'])
            if a is None: continue
            mn = 0.0 if a.did_not_play or pd.isna(a.minutes) else a.minutes
            err['minutes'].append(abs(mn - m[p['aid']]))
            for s in E.BASE:
                rate = (p['ssum'][s] + k*R['lg'][s])/(p['msum'] + k) if p['msum'] + k > 0 else 0.0
                y = 0.0 if pd.isna(getattr(a, s)) else getattr(a, s)
                err[s].append(abs(y - m[p['aid']]*rate))
    return {s: round(float(mean(v)), 4) for s, v in err.items()}, len(err['minutes'])
grid = []
for w, k, norm in itertools.product((0.0, 0.3, 0.6), (0.0, 50.0, 150.0), (False, True)):
    r, n = ev(w, k, norm); grid.append(dict(w_last5=w, k_min=k, normalize_200=norm, n=n, mae=r)); print(grid[-1])
Path(A.out).write_text(json.dumps(dict(status="RESEARCH_ONLY_PAPER_0U", window=["2026-11-15", "2026-11-29"],
    box_sha256=E.file_sha(A.box), chosen=dict(w_last5=0.6, k_min={"points": 50, "rebounds": 50, "assists": 50, "3pm": 0},
    normalize_200=False), grid=grid), indent=1) + "\n")
