"""CBB adapter over the frozen v2.2 dev table (seasons 2024-25 and 2025-26 only) + the v2.3 checkpoint (full_lam200).
Lines: ESPN core-odds closes (provider 100 DraftKings, 58 ESPN BET) = asserted_close_untimed, cross-checked against the
independent JDSB123 DK pre-tip snapshot (exact line match 89.0%, within 1 pt 98.8%, n=1,381). D5-inconsistent closes dropped."""
import os, sys, math, pickle
from datetime import date
from .base import Adapter
from ..buckets import cbb_phase
from ..guard import assert_no_spent_holdout

R = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")
for p in ("cbb_challenger_v22", "cbb_calibration_audit", "cbb_challenger_v23"):
    sys.path.insert(0, os.path.join(R, p))

DEFAULT_CACHE = "/workspace/cbb_audit_grok/tab_v22_dev.pkl"
BOOKS = {"DraftKings": "draftkings", "ESPN BET": "espn_bet"}
phi = lambda z: 0.5 * (1 + math.erf(z / math.sqrt(2)))


def load_tab(cache=DEFAULT_CACHE):
    tab = pickle.load(open(cache, "rb"))
    assert all(x["g"]["season"] in (2025, 2026) for x in tab), "dev table must hold only 2024-25 / 2025-26"
    assert_no_spent_holdout("CBB", [x["g"]["d"] for x in tab], "(CBB dev table)")
    return tab


def v23_residuals(tab):
    import market_residual as mr
    return {k: {r["g"]["id"]: r["pred_resid"] for r in mr.walk(mr.market_rows(tab, k), k, 200, date(2025, 1, 1), use_model=True, use_team=True)}
            for k in ("margin", "total")}


class CBBAdapter(Adapter):
    sport = "CBB"; name = "cbb_v22_v23_dev"

    def __init__(self, cache=DEFAULT_CACHE, tab=None, v23=None):
        self.tab = tab if tab is not None else load_tab(cache)
        self.v23 = v23 if v23 is not None else v23_residuals(self.tab)
        self.by_id = {x["g"]["id"]: x for x in self.tab}

    def games(self):
        return {x["g"]["id"]: dict(season=x["g"]["season"], date=x["g"]["d"], phase=cbb_phase(x["g"]["d"], x["g"]["season"]),
                                   margin=x["am"], total=x["at"], home_win=1.0 if x["am"] > 0 else 0.0) for x in self.tab}

    def lines(self):
        import evaluate_v22 as e22
        out = []
        for x in self.tab:
            for raw, key in BOOKS.items():
                o = x["g"].get("odds", {}).get(raw)
                if not o: continue
                cl = o["close"]
                if not e22.consistent(cl): continue
                base = dict(game_id=x["g"]["id"], book=key, is_consensus=False, close_trust="asserted_close_untimed", source="espn_core_odds_close")
                km = -cl["spread_home"]
                out.append(dict(base, market="spread", line=km, price_a=cl["spread_home_price"], price_b=cl["spread_away_price"], fav_a=km > 0, fav_b=not (km > 0)))
                if cl["total"] is not None:
                    out.append(dict(base, market="total", line=cl["total"], price_a=cl["over_price"], price_b=cl["under_price"]))
                if cl.get("ml_home") is not None and cl.get("ml_away") is not None:
                    out.append(dict(base, market="moneyline", line=None, price_a=cl["ml_home"], price_b=cl["ml_away"]))
        return out

    def predictions(self):
        """v22 = frozen independent model (normal pricer); v23 = market + predicted residual (needs the line, so computed per record)."""
        out = {}
        for x in self.tab:
            gid = x["g"]["id"]
            out[(gid, "spread")] = dict(point={"v22": x["m"]}, sd=x["sig_m"])
            out[(gid, "total")] = dict(point={"v22": x["t"]}, sd=x["sig_t"])
            out[(gid, "moneyline")] = dict(prob={"v22": float(x["p"])})
        return out

    def records(self):
        recs = super().records()
        P = self.predictions()
        for r in recs:
            if r["market"] in ("spread", "total"):
                kind = "margin" if r["market"] == "spread" else "total"
                sd = P[(r["game_id"], r["market"])]["sd"]
                if r["game_id"] in self.v23[kind]:
                    r["point"]["v23"] = r["line"] + self.v23[kind][r["game_id"]]
                r["prob"]["v22"] = 1 - phi((r["line"] - r["point"]["v22"]) / sd)
        return recs


def segments():
    return {"DK_2025_26": lambda r: r["book"] == "draftkings" and r["season"] == 2026,
            "ESPNBET_2024_25": lambda r: r["book"] == "espn_bet" and r["season"] == 2025}
