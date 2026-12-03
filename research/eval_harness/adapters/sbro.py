"""NBA / NHL adapter over the SBRO archive mirrored by finned-tech/sportsbookreview-scraper (scraper MIT; data = sportsbookreviewsonline
'close' moneylines, book UNATTRIBUTED, no timestamp -> asserted_close_untimed, NOT development-grade). Seasons 2011-2022.
Naive model (fixed a-priori, not tuned): Elo with 1/3 between-season regression; NBA K=20 home +100; NHL K=6 home +33.
Moneyline only (pushes impossible; NHL closes include OT/SO)."""
import json, collections
from datetime import date
from .base import Adapter
from ..buckets import month_phase

RAW = "/workspace/odds_registry/odds_data/raw/github/finned-tech_sportsbookreview-scraper/data"
PARAMS = {"NBA": (20.0, 100.0), "NHL": (6.0, 33.0)}
REG = 1 / 3


class SBROAdapter(Adapter):
    def __init__(self, sport):
        self.sport = sport; self.name = f"sbro_{sport.lower()}_naive"
        rows = json.load(open(f"{RAW}/{sport.lower()}_archive_10Y.json")); G = []
        for i, r in enumerate(rows):
            try:
                d = str(int(r["date"])); hs, as_ = int(r["home_final"]), int(r["away_final"])
                ml_h, ml_a = float(r["home_close_ml"]), float(r["away_close_ml"])
            except (KeyError, TypeError, ValueError):
                continue
            if hs == as_: continue
            G.append(dict(id=f"{sport}:{i}", season=int(r["season"]), d=date(int(d[:4]), int(d[4:6]), int(d[6:8])), home=r["home_team"], away=r["away_team"],
                          hs=hs, as_=as_, mlh=ml_h, mla=ml_a))
        self.G = sorted(G, key=lambda g: (g["d"], g["id"]))

    def games(self):
        return {g["id"]: dict(season=g["season"], date=g["d"], phase=month_phase(g["d"]), margin=g["hs"] - g["as_"], total=g["hs"] + g["as_"],
                              home_win=1.0 if g["hs"] > g["as_"] else 0.0) for g in self.G}

    def lines(self):
        ok = lambda a: abs(a) >= 100
        return [dict(game_id=g["id"], market="moneyline", book="unattributed:sbro", is_consensus=False, close_trust="asserted_close_untimed",
                     source="sbro_archive_close (finned-tech mirror)", line=None, price_a=g["mlh"], price_b=g["mla"]) for g in self.G if ok(g["mlh"]) and ok(g["mla"])]

    def predictions(self):
        K, HFA = PARAMS[self.sport]; elo = collections.defaultdict(lambda: 1500.0); out = {}; season = None
        by = collections.defaultdict(list)
        for g in self.G: by[g["d"]].append(g)
        for d in sorted(by):
            s = by[d][0]["season"]
            if season is not None and s != season:
                for t in list(elo): elo[t] = 1500 + (1 - REG) * (elo[t] - 1500)
            season = s; pend = []
            for g in by[d]:
                p = 1 / (1 + 10 ** (-((elo[g["home"]] + HFA) - elo[g["away"]]) / 400)); out[(g["id"], "moneyline")] = dict(prob={"elo": p}); pend.append((g, p))
            for g, p in pend:
                y = 1.0 if g["hs"] > g["as_"] else 0.0; elo[g["home"]] += K * (y - p); elo[g["away"]] -= K * (y - p)
        return out
