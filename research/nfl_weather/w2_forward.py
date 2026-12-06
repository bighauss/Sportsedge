"""W2 forward: pre-kickoff NWS snapshot -> per-game prop multipliers (frozen W2 coefficients). No prices. PAPER / 0u."""
import json, re, sys
sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
from w1_totals import WET, NOT_WET

snap, W2, out = json.load(open(sys.argv[1])), json.load(open(sys.argv[2]))["families"], sys.argv[3]
rows = []
for w in snap["rows"]:
    if w["status"] == "NOT_APPLICABLE_DOME":
        wx = dict(wind_x=0, cold_x=0, precip=0, wx_status="INDOOR")
    elif w["status"] != "OK":
        wx = dict(wind_x=0, cold_x=0, precip=0, wx_status="WEATHER_MISSING")
    else:
        mph = max(int(x) for x in re.findall(r"\d+", w["wind"]))
        wet = (w.get("precip_pct") or 0) >= 50 and WET.search(w["short"]) and not NOT_WET.search(w["short"])
        wx = dict(wind_x=max(mph - 10, 0), cold_x=max(40 - w["temp_f"], 0), precip=1 if wet else 0, wx_status="OK")
    m = {f: round(1 + p["b_wind"] * wx["wind_x"] + p["b_cold"] * wx["cold_x"] + p["b_precip"] * wx["precip"], 4)
         for f, p in W2.items()}
    rows.append(dict(home=w["home"], away=w["away"], kickoff_utc=w["kickoff_utc"], **wx, multipliers=m,
                     forecast_fetched_utc=w.get("fetched_utc"), forecast_sha256=w.get("raw_sha256")))
json.dump(dict(model="W2", status="FORWARD_MULTIPLIERS_NO_PRICES_PAPER_0U", rows=rows), open(out, "w"), indent=1)
for r in rows:
    print(r["away"], "@", r["home"], r["wx_status"], {k: r["multipliers"][k] for k in ("passing_yards", "receiving_yards", "rushing_yards")})
