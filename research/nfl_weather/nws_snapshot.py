"""Point-in-time NWS (api.weather.gov, free public API) hourly-forecast snapshot for outdoor NFL venues.
Raw JSON stays LOCAL with its SHA-256; the public summary keeps the forecast hour nearest kickoff. Descriptive only:
nothing here changes a model, a probability or an enrollment gate. PAPER / 0u."""
import hashlib, json, os, sys, time, urllib.request
from datetime import datetime, timezone

UA = {"User-Agent": "sportsedge-research (generic)", "Accept": "application/geo+json"}
# home team -> (venue, lat, lon, roof); domes / closed roofs are recorded as NOT_APPLICABLE_DOME
VENUES = {"CLE": ("Huntington Bank Field", 41.5061, -81.6995, "outdoors"),
          "CHI": ("Soldier Field", 41.8623, -87.6167, "outdoors"),
          "TEN": ("Nissan Stadium", 36.1665, -86.7713, "outdoors"),
          "DEN": ("Empower Field", 39.7439, -105.0201, "outdoors"),
          "PIT": ("Acrisure Stadium", 40.4468, -80.0158, "outdoors"),
          "NYG": ("MetLife Stadium", 40.8135, -74.0745, "outdoors"),
          "NE": ("Gillette Stadium", 42.0909, -71.2643, "outdoors"),
          "TB": ("Raymond James Stadium", 27.9759, -82.5033, "outdoors"),
          "SEA": ("Lumen Field", 47.5952, -122.3316, "outdoors"),
          "ATL": ("Mercedes-Benz Stadium", None, None, "dome"), "NO": ("Caesars Superdome", None, None, "dome"),
          "ARI": ("State Farm Stadium", None, None, "retractable"), "MIN": ("U.S. Bank Stadium", None, None, "dome")}


def get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30) as r:
        return r.read()


def main(games_json, raw_dir, out):
    games = json.load(open(games_json))  # [{home, away, kickoff_utc}]
    os.makedirs(raw_dir, exist_ok=True)
    rows = []
    for g in games:
        name, lat, lon, roof = VENUES[g["home"]]
        row = dict(g, venue=name, roof=roof)
        if lat is None:
            rows.append(dict(row, status="NOT_APPLICABLE_DOME")); continue
        try:
            pt = json.loads(get(f"https://api.weather.gov/points/{lat},{lon}"))
            raw = get(pt["properties"]["forecastHourly"])
            fetched = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            sha = hashlib.sha256(raw).hexdigest()
            open(os.path.join(raw_dir, f"{g['home']}_{sha[:12]}.json"), "wb").write(raw)
            d = json.loads(raw)["properties"]
            ko = datetime.fromisoformat(g["kickoff_utc"].replace("Z", "+00:00"))
            per = min(d["periods"], key=lambda p: abs(datetime.fromisoformat(p["startTime"]) - ko))
            rows.append(dict(row, status="OK", fetched_utc=fetched, raw_sha256=sha,
                             forecast_generated=d.get("generatedAt"), period_start=per["startTime"],
                             temp_f=per["temperature"], wind=per["windSpeed"], wind_dir=per["windDirection"],
                             precip_pct=(per.get("probabilityOfPrecipitation") or {}).get("value"),
                             short=per["shortForecast"]))
        except Exception as e:  # recorded, never imputed
            rows.append(dict(row, status="FETCH_FAILED", error=type(e).__name__))
        time.sleep(1)
    json.dump(dict(source="api.weather.gov hourly forecast (NWS, public)", rows=rows), open(out, "w"), indent=1)
    for r in rows:
        print(r["away"], "@", r["home"], r["status"], r.get("temp_f"), r.get("wind"), r.get("precip_pct"), r.get("short"))


if __name__ == "__main__":
    main(*sys.argv[1:4])
