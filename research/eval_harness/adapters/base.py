"""Adapter contract. A new sport only implements three methods; the base class joins, validates provenance and enforces the
spent-holdout guard. Lines carry their provenance class; consensus can never be labelled DraftKings (records.validate)."""
from ..records import validate
from ..guard import assert_no_spent_holdout


class Adapter:
    sport = None
    name = None

    def games(self):
        """-> {game_id: dict(season, date, phase, margin, total, home_win, **extra)} (final games only)."""
        raise NotImplementedError

    def lines(self):
        """-> list of dict(game_id, market, book, is_consensus, close_trust, line, price_a, price_b, source[, fav_a, fav_b])."""
        raise NotImplementedError

    def predictions(self):
        """-> {(game_id, market): dict(point={arm: x}, prob={arm: p}, pit={arm: u})}. Must be point-in-time (prior data only)."""
        raise NotImplementedError

    ACTUAL = {"spread": "margin", "total": "total", "moneyline": "home_win", "h1_spread": "h1_margin", "h1_total": "h1_total"}

    def records(self):
        G = self.games()
        assert_no_spent_holdout(self.sport, [g["date"] for g in G.values()], f"({self.name} games)")
        P = self.predictions(); out = []
        for L in self.lines():
            g = G.get(L["game_id"])
            if g is None: continue
            act = g.get(self.ACTUAL[L["market"]])
            if act is None: continue
            pr = P.get((L["game_id"], L["market"]), {})
            r = dict(sport=self.sport, season=g["season"], game_id=L["game_id"], date=g["date"], phase=g["phase"], market=L["market"],
                     book=L["book"], is_consensus=L["is_consensus"], close_trust=L["close_trust"], source=L.get("source"),
                     line=L.get("line"), price_a=L.get("price_a"), price_b=L.get("price_b"), actual=act,
                     point=dict(pr.get("point", {})), prob=dict(pr.get("prob", {})), pit=dict(pr.get("pit", {})))  # copies: records must never share prediction dicts
            for k in ("fav_a", "fav_b", "bet_price_a", "bet_price_b"):
                if k in L: r[k] = L[k]
            out.append(validate(r))
        return out
