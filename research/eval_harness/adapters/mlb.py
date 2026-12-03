"""MLB adapter. Games/results: archangel0x01 Kaggle 'mlb-sportsbook-odds-and-results' games table (MIT, uploader-asserted).
Lines (provenance-labelled, never relabelled):
  * consensus:teamrankings - last line_history snapshot strictly before first pitch (snapshot_pre_commence; CONSENSUS, never DK).
    This is the only timestamped MLB line available free -> the development-grade benchmark (2018-2023).
  * draftkings / draftkings_(old) 'last_listed' (archived_final_untimed; ESPN-derived per the registry cross-check) - reported
    separately as a non-development-grade comparison only.
Naive model (fixed a-priori constants, NOT tuned): Elo (K=4, home +24, 1/3 regression to 1500 between seasons) for the
moneyline; exponentially weighted team runs scored/allowed (alpha=0.03) for the total, with P(over) from a normal whose sd is the
rolling sd of prior total residuals. Everything is point-in-time (state updated only after each game day)."""
import math, collections
from datetime import date
import numpy as np
import pandas as pd
from .base import Adapter
from ..buckets import month_phase

RAW = "/workspace/odds_registry/odds_data/raw/kaggle/archangel0x01_mlb-sportsbook-odds-and-results/files"
NORM = "/workspace/odds_registry/odds_data/normalized"
K, HFA, REG, ALPHA, LEAGUE_RUNS = 4.0, 24.0, 1 / 3, 0.03, 4.5
phi = lambda z: 0.5 * (1 + math.erf(z / math.sqrt(2)))


class MLBAdapter(Adapter):
    sport = "MLB"; name = "mlb_archangel_naive"

    def __init__(self, seasons=range(2018, 2027), books=("consensus:teamrankings",)):
        g = pd.read_parquet(f"{RAW}/games.parquet")
        g = g[g.status.astype(str).str.startswith("Final") & g.home_score.notna() & g.away_score.notna()].copy()
        g["season_i"] = g.season.astype(str).str[:4].astype(int)
        g = g[g.season_i.isin(list(seasons))]
        g["d"] = pd.to_datetime(g.date).dt.date
        self.g = g.sort_values(["d", "game_id"]); self.books = books

    def games(self):
        out = {}
        for r in self.g.itertuples():
            hs, as_ = int(r.home_score), int(r.away_score)
            out[f"MLB:{r.game_id}"] = dict(season=r.season_i, date=r.d, phase=month_phase(r.d), margin=hs - as_, total=hs + as_,
                                           home_win=1.0 if hs > as_ else 0.0, home=r.home_team, away=r.away_team,
                                           commence=r.start_time_utc.strftime("%Y-%m-%dT%H:%M:%SZ") if pd.notna(r.start_time_utc) else None)
        return out

    def lines(self):
        out = []; ids = {f"MLB:{i}" for i in self.g.game_id}
        if "consensus:teamrankings" in self.books:
            d = pd.read_parquet(f"{NORM}/archangel0x01_line_history.parquet")
            d = d[(d.sport == "MLB") & d.source_event_id.isin(ids) & d.market.isin(["moneyline", "total"]) & (d.timestamp_utc < d.commence_utc)]
            d = d.sort_values("timestamp_utc").groupby(["source_event_id", "market", "side"]).tail(1)
            out += self._pairs(d, "consensus:teamrankings", True, "snapshot_pre_commence", "archangel_line_history_last_pre_commence")
        for bk in [b for b in self.books if b.startswith("draftkings")]:
            d = pd.read_parquet(f"{NORM}/archangel0x01_kaggle.parquet")
            d = d[(d.sport == "MLB") & (d.sportsbook == bk) & (d.timestamp_kind == "last_listed") & d.source_event_id.isin(ids) & d.market.isin(["moneyline", "total"])]
            d = d.groupby(["source_event_id", "market", "side"]).tail(1)
            out += self._pairs(d, bk, False, "archived_final_untimed", "archangel_bookmaker_odds_last_listed (ESPN-derived)")
        return out

    @staticmethod
    def _pairs(d, book, cons, trust, src):
        out = []; by = collections.defaultdict(dict)
        for r in d.itertuples():
            by[(r.source_event_id, r.market)][r.side] = (r.line, r.price_american)
        for (gid, mk), s in by.items():
            if mk == "moneyline" and {"home", "away"} <= set(s):
                out.append(dict(game_id=gid, market="moneyline", book=book, is_consensus=cons, close_trust=trust, source=src, line=None,
                                price_a=float(s["home"][1]), price_b=float(s["away"][1])))
            elif mk == "total" and {"over", "under"} <= set(s) and s["over"][0] == s["under"][0] and not math.isnan(s["over"][0]):
                out.append(dict(game_id=gid, market="total", book=book, is_consensus=cons, close_trust=trust, source=src, line=float(s["over"][0]),
                                price_a=float(s["over"][1]), price_b=float(s["under"][1])))
        return out

    def predictions(self):
        elo = collections.defaultdict(lambda: 1500.0); off = collections.defaultdict(lambda: LEAGUE_RUNS); dfn = collections.defaultdict(lambda: LEAGUE_RUNS)
        resid = collections.deque(maxlen=2000); season = None; out = {}
        for d, day in self.g.groupby("d", sort=True):
            s = int(day.season_i.iloc[0])
            if season is not None and s != season:
                for t in list(elo): elo[t] = 1500 + (1 - REG) * (elo[t] - 1500)
            season = s
            sd = float(np.std(resid)) if len(resid) >= 300 else None
            pend = []
            for r in day.itertuples():
                h, a = r.home_team, r.away_team; gid = f"MLB:{r.game_id}"
                p = 1 / (1 + 10 ** (-((elo[h] + HFA) - elo[a]) / 400))
                mu = (off[h] + dfn[a]) / 2 + (off[a] + dfn[h]) / 2
                out[(gid, "moneyline")] = dict(prob={"elo": p})
                out[(gid, "total")] = dict(point={"ewma": mu}, sd=sd)
                pend.append((h, a, int(r.home_score), int(r.away_score), p, mu))
            for h, a, hs, as_, p, mu in pend:  # update only after the whole day (point-in-time)
                y = 1.0 if hs > as_ else 0.0
                elo[h] += K * (y - p); elo[a] -= K * (y - p)
                off[h] += ALPHA * (hs - off[h]); dfn[a] += ALPHA * (hs - dfn[a]); off[a] += ALPHA * (as_ - off[a]); dfn[h] += ALPHA * (as_ - dfn[h])
                resid.append(hs + as_ - mu)
        return out

    def records(self):
        recs = super().records(); P = self.predictions(); keep = []
        for r in recs:
            if r["market"] == "total":
                sd = P[(r["game_id"], "total")]["sd"]
                if sd is None: continue
                mu = r["point"]["ewma"]
                r["prob"]["ewma"] = 1 - phi((r["line"] - mu) / sd); r["pit"]["ewma"] = phi((r["actual"] - mu) / sd)
            keep.append(r)
        return keep
