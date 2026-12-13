"""Static NFL venues for Week 15+ weather and schedule joins. PAPER / 0u.

Source: public stadium coordinates and roof status (nflverse / open data).
No model consumption. Fail-closed if a team is missing.
"""
import csv
from pathlib import Path

VENUES = {
    "ARI": {"stadium_id": "ARI", "roof": "retractable", "lat": 33.5276, "lon": -112.2626},
    "ATL": {"stadium_id": "ATL", "roof": "retractable", "lat": 33.7554, "lon": -84.4008},
    "BAL": {"stadium_id": "BAL", "roof": "open", "lat": 39.2780, "lon": -76.6227},
    "BUF": {"stadium_id": "BUF", "roof": "open", "lat": 42.7738, "lon": -78.7870},
    "CAR": {"stadium_id": "CAR", "roof": "open", "lat": 35.2258, "lon": -80.8528},
    "CHI": {"stadium_id": "CHI", "roof": "open", "lat": 41.8623, "lon": -87.6167},
    "CIN": {"stadium_id": "CIN", "roof": "open", "lat": 39.0955, "lon": -84.5161},
    "CLE": {"stadium_id": "CLE", "roof": "open", "lat": 41.5061, "lon": -81.6995},
    "DAL": {"stadium_id": "DAL", "roof": "retractable", "lat": 32.7473, "lon": -97.0945},
    "DEN": {"stadium_id": "DEN", "roof": "open", "lat": 39.7439, "lon": -105.0201},
    "DET": {"stadium_id": "DET", "roof": "fixed", "lat": 42.3400, "lon": -83.0456},
    "GB":  {"stadium_id": "GB",  "roof": "open", "lat": 44.5013, "lon": -88.0622},
    "HOU": {"stadium_id": "HOU", "roof": "retractable", "lat": 29.6847, "lon": -95.4107},
    "IND": {"stadium_id": "IND", "roof": "fixed", "lat": 39.7601, "lon": -86.1639},
    "JAX": {"stadium_id": "JAX", "roof": "open", "lat": 30.3239, "lon": -81.6373},
    "KC":  {"stadium_id": "KC",  "roof": "open", "lat": 39.0489, "lon": -94.4839},
    "LV":  {"stadium_id": "LV",  "roof": "fixed", "lat": 36.0909, "lon": -115.1833},
    "LAC": {"stadium_id": "LAC", "roof": "fixed", "lat": 33.9535, "lon": -118.3390},
    "LAR": {"stadium_id": "LAR", "roof": "fixed", "lat": 33.9535, "lon": -118.3390},
    "MIA": {"stadium_id": "MIA", "roof": "open", "lat": 25.9580, "lon": -80.2389},
    "MIN": {"stadium_id": "MIN", "roof": "fixed", "lat": 44.9738, "lon": -93.2575},
    "NE":  {"stadium_id": "NE",  "roof": "open", "lat": 42.0909, "lon": -71.2643},
    "NO":  {"stadium_id": "NO",  "roof": "fixed", "lat": 29.9511, "lon": -90.0812},
    "NYG": {"stadium_id": "NYG", "roof": "open", "lat": 40.8128, "lon": -74.0742},
    "NYJ": {"stadium_id": "NYJ", "roof": "open", "lat": 40.8128, "lon": -74.0742},
    "PHI": {"stadium_id": "PHI", "roof": "open", "lat": 39.9008, "lon": -75.1675},
    "PIT": {"stadium_id": "PIT", "roof": "open", "lat": 40.4468, "lon": -80.0158},
    "SEA": {"stadium_id": "SEA", "roof": "open", "lat": 47.5952, "lon": -122.3316},
    "SF":  {"stadium_id": "SF",  "roof": "open", "lat": 37.4032, "lon": -121.9698},
    "TB":  {"stadium_id": "TB",  "roof": "open", "lat": 27.9759, "lon": -82.5033},
    "TEN": {"stadium_id": "TEN", "roof": "open", "lat": 36.1665, "lon": -86.7713},
    "WAS": {"stadium_id": "WAS", "roof": "open", "lat": 38.9076, "lon": -76.8645},
}

def load():
    return VENUES

def to_csv(path):
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, ["team", "stadium_id", "roof", "lat", "lon"])
        w.writeheader()
        for team, v in sorted(VENUES.items()):
            w.writerow({"team": team, **v})

if __name__ == "__main__":
    to_csv("venues.csv")
    print(f"wrote {len(VENUES)} teams")
