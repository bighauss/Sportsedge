"""Static NFL venues. PAPER / 0u.

Keyed by nflverse team codes (LA for Rams). Shared stadiums share one stadium_id.
Retractable roofs are unknown pregame — weather must treat them as unknown, not open.
Fail-closed: get(team) raises on unknown codes. get_for_game raises on neutral sites.
"""
import csv

VENUES = {
    "ARI": {"stadium_id": "statefarm", "roof": "retractable", "lat": 33.5276, "lon": -112.2626},
    "ATL": {"stadium_id": "mercedesbenz", "roof": "retractable", "lat": 33.7554, "lon": -84.4008},
    "BAL": {"stadium_id": "mtbank", "roof": "open", "lat": 39.2780, "lon": -76.6227},
    "BUF": {"stadium_id": "highmark", "roof": "open", "lat": 42.7738, "lon": -78.7870},
    "CAR": {"stadium_id": "bankofamerica", "roof": "open", "lat": 35.2258, "lon": -80.8528},
    "CHI": {"stadium_id": "soldier", "roof": "open", "lat": 41.8623, "lon": -87.6167},
    "CIN": {"stadium_id": "paycor", "roof": "open", "lat": 39.0955, "lon": -84.5161},
    "CLE": {"stadium_id": "huntington", "roof": "open", "lat": 41.5061, "lon": -81.6995},
    "DAL": {"stadium_id": "att", "roof": "retractable", "lat": 32.7473, "lon": -97.0945},
    "DEN": {"stadium_id": "empower", "roof": "open", "lat": 39.7439, "lon": -105.0201},
    "DET": {"stadium_id": "ford", "roof": "fixed", "lat": 42.3400, "lon": -83.0456},
    "GB":  {"stadium_id": "lambeau", "roof": "open", "lat": 44.5013, "lon": -88.0622},
    "HOU": {"stadium_id": "nrg", "roof": "retractable", "lat": 29.6847, "lon": -95.4107},
    "IND": {"stadium_id": "lucas", "roof": "retractable", "lat": 39.7601, "lon": -86.1639},
    "JAX": {"stadium_id": "everbank", "roof": "open", "lat": 30.3239, "lon": -81.6373},
    "KC":  {"stadium_id": "arrowhead", "roof": "open", "lat": 39.0489, "lon": -94.4839},
    "LV":  {"stadium_id": "allegiant", "roof": "fixed", "lat": 36.0909, "lon": -115.1833},
    "LAC": {"stadium_id": "sofi", "roof": "fixed", "lat": 33.9535, "lon": -118.3390},
    "LA":  {"stadium_id": "sofi", "roof": "fixed", "lat": 33.9535, "lon": -118.3390},
    "MIA": {"stadium_id": "hardrock", "roof": "open", "lat": 25.9580, "lon": -80.2389},
    "MIN": {"stadium_id": "usbank", "roof": "fixed", "lat": 44.9738, "lon": -93.2575},
    "NE":  {"stadium_id": "gillette", "roof": "open", "lat": 42.0909, "lon": -71.2643},
    "NO":  {"stadium_id": "caesars", "roof": "fixed", "lat": 29.9511, "lon": -90.0812},
    "NYG": {"stadium_id": "metlife", "roof": "open", "lat": 40.8128, "lon": -74.0742},
    "NYJ": {"stadium_id": "metlife", "roof": "open", "lat": 40.8128, "lon": -74.0742},
    "PHI": {"stadium_id": "lincoln", "roof": "open", "lat": 39.9008, "lon": -75.1675},
    "PIT": {"stadium_id": "acrisure", "roof": "open", "lat": 40.4468, "lon": -80.0158},
    "SEA": {"stadium_id": "lumen", "roof": "open", "lat": 47.5952, "lon": -122.3316},
    "SF":  {"stadium_id": "levi", "roof": "open", "lat": 37.4032, "lon": -121.9698},
    "TB":  {"stadium_id": "raymondjames", "roof": "open", "lat": 27.9759, "lon": -82.5033},
    "TEN": {"stadium_id": "nissan", "roof": "open", "lat": 36.1665, "lon": -86.7713},
    "WAS": {"stadium_id": "fedex", "roof": "open", "lat": 38.9076, "lon": -76.8645},
}

ALIASES = {"LAR": "LA"}

def get(team):
    code = ALIASES.get(team, team)
    if code not in VENUES:
        raise KeyError(f"UNKNOWN_TEAM:{team}")
    return VENUES[code]

def get_for_game(home, neutral_site=False):
    if neutral_site:
        raise KeyError("NEUTRAL_SITE_UNMAPPED")
    return get(home)

def load():
    return VENUES

def to_csv(path):
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, ["team", "stadium_id", "roof", "lat", "lon"], lineterminator="\n")
        w.writeheader()
        for team, v in sorted(VENUES.items()):
            w.writerow({"team": team, **v})

if __name__ == "__main__":
    to_csv("venues.csv")
    print(f"wrote {len(VENUES)} teams")
