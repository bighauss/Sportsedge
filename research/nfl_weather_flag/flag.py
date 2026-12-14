"""Informational NFL outdoor-game weather flag (no probability change).

research/nfl_weather_terms found no gain from weather terms, so this only labels
card rows. Input CSV: game_id,kickoff_utc,roof,lat,lon. Roof "outdoors"/"open"
-> fetch; "dome"/"closed"/"fixed" -> INDOOR (no fetch); retractable, blank or
anything else -> ROOF_UNKNOWN (the roof state is not known pregame, so it is
neither labelled indoor nor fetched). Missing coordinates -> NO_DATA.
Fetch failures -> NO_DATA with reason; nothing is estimated. Raw bytes and
sha256 receipts come from models/cfb/cfb_run_it.live_weather.
"""
import argparse, csv, datetime as dt, json, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from models.cfb import cfb_run_it as W  # noqa: E402

WIND_MPH = 15.0
OUTDOOR_ROOFS = ("outdoors", "open")
INDOOR_ROOFS = ("dome", "closed", "fixed")


def flags(v):
    out = []
    if v["windSpeed"] >= WIND_MPH: out.append(f"WIND {v['windSpeed']:.0f}mph")
    if v["precipitation_type"] != "none": out.append(v["precipitation_type"].upper())
    return out


def game_flag(row, raw, receipts, **get):
    roof = (row.get("roof") or "").strip().lower()
    if roof in INDOOR_ROOFS:
        return {"game_id": row["game_id"], "status": "INDOOR", "flags": ""}
    if roof not in OUTDOOR_ROOFS:  # fail closed: retractable/blank/unknown
        return {"game_id": row["game_id"], "status": "ROOF_UNKNOWN", "flags": f"roof={roof or 'blank'}"}
    try:
        lat, lon = float(row["lat"]), float(row["lon"])
    except (KeyError, TypeError, ValueError):
        return {"game_id": row["game_id"], "status": "NO_DATA", "flags": "missing coordinates"}
    try:
        v = W.live_weather(lat, lon, dt.datetime.fromisoformat(row["kickoff_utc"].replace("Z", "+00:00")), row["game_id"], raw, receipts, **get)
    except Exception as e:  # fail closed: label only, never estimate
        return {"game_id": row["game_id"], "status": "NO_DATA", "flags": str(e)[:120]}
    return {"game_id": row["game_id"], "status": "OK", "flags": "; ".join(flags(v)), "source": v.get("source")}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("games"); ap.add_argument("out"); ap.add_argument("receipts")
    a = ap.parse_args(argv)
    raw, rec = {}, []
    rows = [game_flag(r, raw, rec) for r in csv.DictReader(open(a.games))]
    with open(a.out, "w", newline="") as f:
        w = csv.DictWriter(f, ["game_id", "status", "flags", "source"]); w.writeheader(); w.writerows(rows)
    json.dump(rec, open(a.receipts, "w"), indent=1)


if __name__ == "__main__":
    main()
