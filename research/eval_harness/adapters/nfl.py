"""NFL adapter (AUDIT ONLY: no frozen NFL code is imported or changed). Games: archangel0x01 Kaggle NFL games table (MIT, uploader-
asserted). Lines: consensus:teamrankings last line_history snapshot before kickoff (snapshot_pre_commence; consensus, never DK)
2017-2023 = the only timestamped free NFL lines. Naive model (fixed a-priori, not tuned): Elo K=20, home +48 (neutral 0 not
flagged -> home applied), margin = diff/25, sd 13.5, 1/3 regression between seasons."""
import math, collections
import pandas as pd
from .base import Adapter
from .mlb import MLBAdapter
from ..buckets import month_phase

RAW = "/workspace/odds_registry/odds_data/raw/kaggle/archangel0x01_nfl-sportsbook-odds-and-results/files"
NORM = "/workspace/odds_registry/odds_data/normalized"
K, HFA, PPE, SD, REG = 20.0, 48.0, 25.0, 13.5, 1 / 3
phi = lambda z: 0.5 * (1 + math.erf(z / math.sqrt(2)))


class NFLAdapter(Adapter):
    sport = "NFL"; name = "nfl_archangel_naive_audit"

    def __init__(self):
        g = pd.read_parquet(f"{RAW}/games.parquet")
        g = g[g.status.astype(str).str.startswith("Final") & g.home_score.notna() & g.away_score.notna()].copy()
        g["season_i"] = g.season.astype(str).str[:4].astype(int); g["d"] = pd.to_datetime(g.date).dt.date
        self.g = g.sort_values(["d", "game_id"])

    def games(self):
        return {f"NFL:{r.game_id}": dict(season=r.season_i, date=r.d, phase=month_phase(r.d), margin=int(r.home_score) - int(r.away_score),
                                         total=int(r.home_score) + int(r.away_score), home_win=1.0 if r.home_score > r.away_score else (0.5 if r.home_score == r.away_score else 0.0))
                for r in self.g.itertuples()}

    def lines(self):
        ids = {f"NFL:{i}" for i in self.g.game_id}
        d = pd.read_parquet(f"{NORM}/archangel0x01_line_history.parquet")
        d = d[(d.sport == "NFL") & d.source_event_id.isin(ids) & d.market.isin(["moneyline", "spread"]) & (d.timestamp_utc < d.commence_utc)]
        d = d.sort_values("timestamp_utc").groupby(["source_event_id", "market", "side"]).tail(1)
        by = collections.defaultdict(dict); out = []
        for r in d.itertuples(): by[(r.source_event_id, r.market)][r.side] = (r.line, r.price_american)
        for (gid, mk), s in by.items():
            if not {"home", "away"} <= set(s): continue
            base = dict(game_id=gid, book="consensus:teamrankings", is_consensus=True, close_trust="snapshot_pre_commence", source="archangel_line_history_last_pre_commence")
            if mk == "moneyline":
                out.append(dict(base, market="moneyline", line=None, price_a=float(s["home"][1]), price_b=float(s["away"][1])))
            elif not math.isnan(s["home"][0]):
                km = -s["home"][0]
                out.append(dict(base, market="spread", line=km, price_a=float(s["home"][1]), price_b=float(s["away"][1]), fav_a=km > 0, fav_b=not km > 0))
        return out

    def predictions(self):
        elo = collections.defaultdict(lambda: 1500.0); out = {}; season = None
        for d, day in self.g.groupby("d", sort=True):
            s = int(day.season_i.iloc[0])
            if season is not None and s != season:
                for t in list(elo): elo[t] = 1500 + (1 - REG) * (elo[t] - 1500)
            season = s; pend = []
            for r in day.itertuples():
                diff = elo[r.home_team] + HFA - elo[r.away_team]; p = 1 / (1 + 10 ** (-diff / 400)); gid = f"NFL:{r.game_id}"
                out[(gid, "spread")] = dict(point={"elo": diff / PPE}); out[(gid, "moneyline")] = dict(prob={"elo": p})
                pend.append((r, p))
            for r, p in pend:
                y = 1.0 if r.home_score > r.away_score else (0.5 if r.home_score == r.away_score else 0.0)
                elo[r.home_team] += K * (y - p); elo[r.away_team] -= K * (y - p)
        return out

    def records(self):
        recs = [r for r in super().records() if not (r["market"] == "moneyline" and r["actual"] == 0.5)]  # ties: push on 2-way ML
        for r in recs:
            if r["market"] == "spread":
                r["prob"]["elo"] = 1 - phi((r["line"] - r["point"]["elo"]) / SD)
        return recs
