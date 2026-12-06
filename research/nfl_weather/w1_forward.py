"""W1 forward: frozen E1 week predictions + pre-kickoff NWS snapshot -> E1W totals. No prices. PAPER / 0u.
Forecast mapping (fixed): wind = max mph in NWS windSpeed text; temp = NWS temperature (F);
precip = 1 if probabilityOfPrecipitation >= 50 AND shortForecast matches the W1 wet regex AND not 'chance'."""
import json, re, sys
sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
from w1_totals import WET, NOT_WET
import wxguard

e1, snap, params = (json.load(open(p)) for p in sys.argv[1:4]); out = sys.argv[4]
wx = {r["home"]: r for r in snap["rows"]}
rows = []
for g in e1["games"]:
    w = wx.get(g["home"])
    base = dict(game_id=g["game_id"], home=g["home"], away=g["away"], e1_total=g["e1_total"])
    if w is None:
        rows.append(dict(base, wx_status="NO_FORECAST_SNAPSHOT", e1w_total=None)); continue
    bad = wxguard.reject(w, g["away"])  # WG1 guards: game identity + forecast fetched before kickoff
    if bad:
        rows.append(dict(base, wx_status=bad, e1w_total=None, forecast_fetched_utc=w.get("fetched_utc"))); continue
    if w["status"] == "NOT_APPLICABLE_DOME":
        wind_x = cold_x = precip = 0.0; st = "INDOOR"
    elif w["status"] != "OK" or wxguard.parse(w) is None:
        wind_x = cold_x = precip = 0.0; st = "WEATHER_MISSING"
    else:
        mph, temp = wxguard.parse(w)
        wet = (w.get("precip_pct") or 0) >= 50 and WET.search(w["short"] or "") and not NOT_WET.search(w["short"] or "")
        wind_x, cold_x, precip, st = max(mph - 10, 0), max(40 - temp, 0), 1.0 if wet else 0.0, "OK"
    adj = params["a0"] + params["b_wind"] * wind_x + params["b_cold"] * cold_x + params["b_precip"] * precip
    rows.append(dict(base, wx_status=st, wind_x=wind_x, cold_x=cold_x, precip=precip, adj=round(adj, 2),
                     e1w_total=round(g["e1_total"] + adj, 2), forecast_fetched_utc=w.get("fetched_utc"),
                     forecast_sha256=w.get("raw_sha256")))
doc = dict(model="E1W", status="FORWARD_PREDICTION_NO_PRICES_PAPER_0U", e1_file_as_of=e1["as_of_utc"], rows=rows)
json.dump(doc, open(out, "w"), indent=1)
for r in rows:
    print(r["away"], "@", r["home"], r["wx_status"], r.get("precip"), r.get("wind_x"), r["e1_total"], "->", r["e1w_total"])
