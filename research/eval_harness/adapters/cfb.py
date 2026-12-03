"""CFB adapter. Results: ESPN FBS scoreboards 2023-2026 (facts only; raw cached outside the repo).
Lines: registry espn_core_odds_cfb - ESPN core-odds 'close' for DraftKings (2026-10-22..25) and ESPN BET (2025-10-23..25) =
asserted_close_untimed (no timestamp). FINDINGS.md: no free historical DK CFB source; the TheOddsGap week is 2-3 days pre-game.
So there is NO development-grade CFB line set; every CFB result here is labelled non-development-grade and tiny-n.
Naive model (fixed a-priori, not tuned): Elo K=20, home +55, margin = Elo diff / 25, sd 15 points, 1/3 regression between seasons."""
import glob, json, math, collections
from datetime import date, datetime, timedelta
import pandas as pd
from .base import Adapter
from ..buckets import month_phase

CACHE = "/workspace/cbb_audit_grok/cfb_cache"
NORM = "/workspace/odds_registry/odds_data/normalized/espn_core_odds_cfb.parquet"
K, HFA, PPE, SD, REG = 20.0, 55.0, 25.0, 15.0, 1 / 3
phi = lambda z: 0.5 * (1 + math.erf(z / math.sqrt(2)))
BOOK = {"draftkings": "draftkings", "espn_bet": "espn_bet"}


def _local_date(iso):
    t = datetime.strptime(iso[:16], "%Y-%m-%dT%H:%M") - timedelta(hours=5)  # ET-ish game date (ESPN dates are UTC)
    return t.date()


class CFBAdapter(Adapter):
    sport = "CFB"; name = "cfb_espn_naive"

    def __init__(self, cache=CACHE):
        G = {}
        for f in sorted(glob.glob(f"{cache}/sb_*.json")):
            season = int(f.split("_")[-3])
            for e in json.load(open(f)).get("events", []):
                c = e["competitions"][0]
                if not c["status"]["type"].get("completed"): continue
                h = [t for t in c["competitors"] if t["homeAway"] == "home"][0]; a = [t for t in c["competitors"] if t["homeAway"] == "away"][0]
                G[e["id"]] = dict(season=season, date=_local_date(e["date"]), utc=e["date"], home=h["team"]["id"], away=a["team"]["id"],
                                  hs=int(h["score"]), as_=int(a["score"]), neutral=bool(c.get("neutralSite")))
        self.G = dict(sorted(G.items(), key=lambda kv: (kv[1]["utc"], kv[0])))

    def games(self):
        return {k: dict(season=g["season"], date=g["date"], phase=month_phase(g["date"]), margin=g["hs"] - g["as_"], total=g["hs"] + g["as_"],
                        home_win=1.0 if g["hs"] > g["as_"] else 0.0) for k, g in self.G.items()}

    def lines(self):
        d = pd.read_parquet(NORM); d = d[(d.timestamp_kind == "close") & (~d.is_consensus) & (d.period == "fg")]
        by = collections.defaultdict(dict)
        for r in d.itertuples(): by[(r.source_event_id, r.sportsbook, r.market)][r.side] = (r.line, r.price_american)
        out = []
        for (gid, bk, mk), s in by.items():
            base = dict(game_id=gid, book=BOOK[bk], is_consensus=False, close_trust="asserted_close_untimed", source="espn_core_odds_close (registry sample)")
            if mk == "spread" and {"home", "away"} <= set(s):
                km = -s["home"][0]
                out.append(dict(base, market="spread", line=km, price_a=s["home"][1], price_b=s["away"][1], fav_a=km > 0, fav_b=not km > 0))
            elif mk == "moneyline" and {"home", "away"} <= set(s):
                out.append(dict(base, market="moneyline", line=None, price_a=s["home"][1], price_b=s["away"][1]))
            elif mk == "total" and {"over", "under"} <= set(s):
                out.append(dict(base, market="total", line=s["over"][0], price_a=s["over"][1], price_b=s["under"][1]))
        return [L for L in out if all(v is not None and not (isinstance(v, float) and math.isnan(v)) for k, v in L.items() if k in ("price_a", "price_b"))]

    def predictions(self):
        elo = collections.defaultdict(lambda: 1500.0); out = {}; season = None
        by = collections.defaultdict(list)
        for k, g in self.G.items(): by[g["date"]].append((k, g))
        for d in sorted(by):
            s = by[d][0][1]["season"]
            if season is not None and s != season:
                for t in list(elo): elo[t] = 1500 + (1 - REG) * (elo[t] - 1500)
            season = s; pend = []
            for k, g in by[d]:
                diff = elo[g["home"]] + (0 if g["neutral"] else HFA) - elo[g["away"]]
                m = diff / PPE; p = 1 / (1 + 10 ** (-diff / 400))
                out[(k, "spread")] = dict(point={"elo": m}); out[(k, "moneyline")] = dict(prob={"elo": p})
                pend.append((g, p))
            for g, p in pend:
                y = 1.0 if g["hs"] > g["as_"] else (0.5 if g["hs"] == g["as_"] else 0.0)
                elo[g["home"]] += K * (y - p); elo[g["away"]] -= K * (y - p)
        return out

    def records(self):
        recs = [r for r in super().records() if r["market"] in ("spread", "moneyline")]
        for r in recs:
            if r["market"] == "spread":
                r["prob"]["elo"] = 1 - phi((r["line"] - r["point"]["elo"]) / SD)
        return recs
