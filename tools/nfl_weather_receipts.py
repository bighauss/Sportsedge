"""Capture pregame Open-Meteo receipts for an NFL board and write the runner's --weather file.

One free Open-Meteo GET per outdoor/open-roof game (no key; personal noncommercial research, CC BY 4.0,
"Weather data by Open-Meteo.com"). Domes, closed and retractable roofs are skipped (the runner treats them
as indoor or leaves weather unset). Original bytes and receipts stay in the private --out directory.

  python tools/nfl_weather_receipts.py --board board.json --out DIR    # writes DIR/weather.json
Board games need away, home and kickoff_utc (ISO, with Z); neutral-site games are skipped.
"""
import argparse, json, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "research" / "nfl_venues")]
from sportsedge.data import open_meteo_pit as OM  # noqa: E402
import venues as V  # noqa: E402

ROOFS = {"open": "OPEN", "outdoors": "OPEN"}


def requests_for(games):
    """(key, request dict) for each game we may fetch; (key, reason) for each skipped game."""
    todo, skipped = [], []
    for g in games:
        key = f"{g['away']}@{g['home']}"
        if g.get("neutral"):
            skipped.append((key, "neutral site unmapped")); continue
        try:
            v = V.get_for_game(g["home"])
        except KeyError as e:
            skipped.append((key, str(e))); continue
        roof = ROOFS.get(v["roof"])
        if roof is None:
            skipped.append((key, f"roof {v['roof']}")); continue
        if not g.get("kickoff_utc"):
            skipped.append((key, "no kickoff_utc")); continue
        todo.append((key, {"schema": OM.SCHEMA, "sport": "NFL", "event_id": key.replace("@", "_at_"),
                           "event_start_utc": g["kickoff_utc"], "venue_id": v["stadium_id"],
                           "latitude": v["lat"], "longitude": v["lon"],
                           "coordinate_source": "research_nfl_venues", "roof_status": roof,
                           "purpose": "PERSONAL_NONCOMMERCIAL_RESEARCH"}))
    return todo, skipped


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--board", required=True); ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    out = Path(a.out); out.mkdir(mode=0o700, parents=True, exist_ok=True)
    (out / "receipts").mkdir(mode=0o700, exist_ok=True)   # OM.capture refuses a missing destination
    todo, skipped = requests_for(json.loads(Path(a.board).read_text()).get("games", []))
    reports = {}
    for key, req in todo:
        rp = out / f"{req['event_id']}.request.json"
        rp.write_text(json.dumps(req, sort_keys=True) + "\n"); rp.chmod(0o600)
        try:
            reports[key] = OM.capture(rp, out / "receipts", terms_reviewed=True)
        except OM.ForecastSourceError as e:
            skipped.append((key, str(e)))
    (out / "weather.json").write_text(json.dumps(reports, indent=1, sort_keys=True) + "\n")
    print(json.dumps({"captured": sorted(reports), "skipped": skipped}, indent=1))
    return 2 if todo and not reports else 0   # games to fetch and nothing captured is a failure, not a quiet {}


if __name__ == "__main__":
    sys.exit(main())
