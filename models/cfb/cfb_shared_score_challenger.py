"""CFB full-game shared-score shadow. Not a fitted model or a card."""
from collections import Counter
from decimal import Decimal, InvalidOperation
import hashlib
import json
import random

# Carry forward the frozen latent widths, not its incompatible team widths.
LATENT_MARGIN_SD = 15.5
LATENT_TOTAL_SD = 15.0
_VERSION = "CFB_SHARED_FINAL_SCORE_V1_PAPER"


def _line(value, *, signed=False):
    if type(value) not in (str,int,float,Decimal) or len(str(value)) > 32:
        raise ValueError("INVALID_LINE")
    try:
        n = Decimal(str(value))
        if (not n.is_finite() or abs(n) > 500 or n % Decimal("0.5")
                or (not signed and n < 0)):
            raise ValueError("INVALID_LINE")
        return int(2*n)
    except InvalidOperation:
        raise ValueError("INVALID_LINE") from None


class ScoreDistribution:
    """Counts both complementary sides against exactly the same score pairs."""

    def __init__(self, pairs):
        self.pairs = tuple(tuple(p) for p in pairs)
        if not self.pairs or not all(len(p)==2 and all(type(s) is int and s >= 0 for s in p)
                                    and p[0]!=p[1] for p in self.pairs):
            raise ValueError("NON_TIED_INTEGER_FINAL_SCORES_REQUIRED")
        self.digest = hashlib.sha256(json.dumps(self.pairs,separators=(",",":")).encode()).hexdigest()
        self._counts = {k:Counter() for k in ("margin","total","home_total","away_total")}
        for h,a in self.pairs:
            for k,v in (("margin",h-a),("total",h+a),("home_total",h),("away_total",a)):
                self._counts[k][v] += 1

    def price(self, market, side, line=None):
        if market in ("moneyline","spread") and side in ("home","away"):
            if market=="moneyline" and line is not None:
                raise ValueError("MONEYLINE_HAS_NO_LINE")
            hist, sign = self._counts["margin"], (1 if side=="home" else -1)
            offset = 0 if market=="moneyline" else _line(line,signed=True)
        elif market in ("total","home_total","away_total") and side in ("over","under"):
            hist, sign = self._counts[market], (1 if side=="over" else -1)
            offset = -sign*_line(line)
        else:
            raise ValueError("UNSUPPORTED_MARKET_OR_SIDE")
        win = sum(n for value,n in hist.items() if 2*sign*value+offset > 0)
        push = sum(n for value,n in hist.items() if 2*sign*value+offset == 0)
        return {"win":win,"push":push,"loss":len(self.pairs)-win-push,"draws":len(self.pairs)}


def fair_decimal(counts):
    """Push-refund fair decimal; no finite quote when there are zero wins."""
    return (counts["win"]+counts["loss"])/counts["win"] if counts["win"] else None


def simulate(home_mean, away_mean, *, draws=8192, seed=17):
    """Draw latent (margin,total), then coerce to integer non-tied final scores.

    Rejected negative/tied pairs are redrawn, not assigned a fictional winner.
    Conditioning and rounding alter the final moments. OT, football key-number
    calibration, and period scores are deliberately not modeled by this version.
    """
    if (type(draws) is not int or not 1 <= draws <= 100000 or type(seed) is not int
            or any(type(m) not in (int,float) or not 0 <= m <= 90 for m in (home_mean,away_mean))):
        raise ValueError("INVALID_SIMULATION_INPUT")
    rng = random.Random(seed)
    pairs = []
    for _ in range(8*draws):
        margin = rng.gauss(home_mean-away_mean,LATENT_MARGIN_SD)
        total = rng.gauss(home_mean+away_mean,LATENT_TOTAL_SD)
        h,a = round((total+margin)/2),round((total-margin)/2)
        if h >= 0 and a >= 0 and h!=a:
            pairs.append((h,a))
            if len(pairs)==draws:
                return ScoreDistribution(pairs)
    raise ValueError("INSUFFICIENT_NON_TIED_DRAWS")


def _market(row, away, home):
    price_type, pick, line = row.get("market"),row.get("pick"),row.get("line")
    if price_type in ("ML","Spread"):
        market = "moneyline" if price_type=="ML" else "spread"
        suffix = "" if market=="moneyline" else f" {float(line):+g}"
        side = next((key for key,team in (("home",home),("away",away)) if pick==team+suffix),None)
        return market,side,line
    market = {"Total":"total", home+" TT":"home_total", away+" TT":"away_total"}.get(price_type)
    return market,row.get("direction"),line


def shadow_report(doc, *, draws=8192, seed=17):
    """Price already-present frozen rows separately, without using book odds."""
    if type(seed) is not int or type(draws) is not int or not 1 <= draws <= 100000:
        raise ValueError("INVALID_SIMULATION_INPUT")
    forecasts, ambiguous, rows = {},set(),[]
    projections = doc.get("model_projections")
    games = projections.get("games") if isinstance(projections, dict) else None
    for game in games if isinstance(games, list) else ():
        if not isinstance(game, dict):
            continue
        gid = game.get("cfbd_game_id")
        if type(gid) not in (str, int):
            continue
        if gid in forecasts:
            ambiguous.add(gid)
        else:
            forecasts[gid] = game
    cache = {}
    for index,row in enumerate(doc["card"]["rows"]):
        if not isinstance(row, dict):
            rows.append({"source_index":index,"status":"HELD","reason":"INVALID_ROW_TYPE"})
            continue
        gid = row.get("gameId")
        entry = {"source_index":index,"status":"HELD","reason":"UNBOUND_OR_UNSUPPORTED_ROW"}
        rows.append(entry)
        if type(gid) not in (str, int):
            continue
        game = forecasts.get(gid)
        if game is None or gid in ambiguous:
            continue
        matchup = game.get("game")
        if not isinstance(matchup, str) or any(
            type(game.get(k)) not in (int, float) or not 0 <= game[k] <= 90 for k in ("pts_home", "pts_away")
        ):
            entry["reason"] = "INVALID_FORECAST_ROW"
            continue
        if row.get("game") != matchup:
            continue
        if str(row.get("market","")).startswith(("1H","2H")):
            entry["reason"] = "NO_PERIOD_DISTRIBUTION"
            continue
        try:
            away,home = game["game"].split(" @ ")
            market,side,line = _market(row,away,home)
            if market is None or side is None or home==away:
                continue
            if gid not in cache:
                game_seed = int.from_bytes(hashlib.sha256(
                    json.dumps([seed,gid],separators=(",",":")).encode()).digest()[:8],"big")
                cache[gid] = simulate(game["pts_home"],game["pts_away"],draws=draws,seed=game_seed)
            d = cache[gid]
            counts = d.price(market,side,line)
        except (TypeError,ValueError,OverflowError):
            continue
        entry.update(status="MODEL_ONLY",reason=None,counts=counts,draw_sha256=d.digest,
                     probabilities={k:counts[k]/draws for k in ("win","push","loss")},
                     fair_decimal=fair_decimal(counts))
    return {"version":_VERSION,"status":"RESEARCH_ONLY_NOT_VALIDATED","seed":seed,"draws":draws,
            "official_counted":0,"approved_stake_u":0,"rows":rows}
