"""Private CFB replay wrapper around the frozen native runner, no provider calls."""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta
import math
from pathlib import Path

from models.cfb.cfb_dk_csv_intake import norm
from sportsedge.control_center import RunRegistry, RunSpec, _utc
from sportsedge.control_center_cbb_worker import _read_pins, _run_offline, _write
from sportsedge.control_center_pipeline import _cfb_weather_original, _json, _need, _pack

_ENDPOINTS = {"games", "advanced", "team_stats", "talent", "returning", "ratings",
              "teams", "venues", "player_rushing", "player_passing", "player_receiving"}
_SOURCES = _ENDPOINTS | {"operator_lines", "cfb_context"}
_CHILD = "import sys;sys.path.insert(0,sys.argv.pop(1));from sportsedge.control_center_cfb_worker import _child;_child(*sys.argv[1:])"
_DK = ("DK", "DraftKings")


def _unique_teams(raw, source):
    rows = _json(raw)
    _need(isinstance(rows, list), "CFB_TEAM_SOURCE_SHAPE_INVALID")
    ids = set()
    for row in rows:
        team = row.get("team") if isinstance(row, dict) else None
        key = norm(team) if isinstance(team, str) else ""
        _need(key, "CFB_TEAM_IDENTITY_MISSING")
        if source == "ratings" and team == "nationalAverages":
            continue  # Frozen SP+ normalizer already excludes this sentinel.
        _need(key not in ids, "CFB_DUPLICATE_" + source.upper() + "_TEAM")
        ids.add(key)


def _stage(spec, stage):
    content, data, hashes = _read_pins(spec, stage, _SOURCES, "operator_lines")
    ctx = _json(data["cfb_context"])
    _need(isinstance(ctx,dict) and "observed" in ctx and not (set(ctx)-{"observed","open_meteo"}) and isinstance(ctx["observed"],dict)
          and set(ctx["observed"])==_SOURCES-{"cfb_context"})
    obs = {k:_utc(v) for k,v in ctx["observed"].items()}
    _need(all(v<=spec.cutoff_utc for v in obs.values()), "CFB_POST_FREEZE_SOURCE")
    obs["cfb_context"]=spec.cutoff_utc
    intake = _json(data["operator_lines"])
    _need(isinstance(intake,dict) and intake.get("book") in _DK and isinstance(intake.get("lines"),list)
          and isinstance(intake.get("props",[]),list) and isinstance(intake.get("injuries"),list),
          "CFB_DK_OR_INJURY_INTAKE_REQUIRED")
    _need(all(isinstance(r,dict) and r.get("book",intake["book"]) in _DK
              for section in ("lines","props") for r in intake.get(section,[])), "CFB_BOOK_MISMATCH")
    for source in ("advanced", "ratings"):
        _unique_teams(data[source], source)
    for section in ("lines", "props"):
        for row in intake.get(section, []):
            if "captured_utc" in row:
                try:
                    captured = _utc(row["captured_utc"])
                except (TypeError, ValueError):
                    raise ValueError("CFB_QUOTE_CLOCK_INVALID") from None
                _need(captured <= obs["operator_lines"], "CFB_QUOTE_AFTER_BOARD_OBSERVATION")
    if intake["injuries"]:
        _need(_utc(intake["injuries_reviewed_utc"])<=spec.cutoff_utc,"CFB_FUTURE_INJURY_INPUT")
    forecasts = ctx.get("open_meteo", [])
    _need(isinstance(forecasts, list), "CFB_WEATHER_INDEX_INVALID")
    return content, data, hashes, obs, intake, forecasts


def _forecast(native, records, cap, cutoff, lat, lon, kickoff, game_id):
    hits = [r for r in records if isinstance(r, dict) and r.get("game_id") == game_id]
    if not hits:
        raise ValueError("OFFLINE_WEATHER_NOT_PINNED")
    reason = "OFFLINE_WEATHER_EVIDENCE_INVALID"
    try:
        _need(len(hits) == 1, reason)
        item = hits[0]
        _need(set(item) == {"game_id", "venue_id", "kickoff_utc", "observed_utc", "url",
                           "sha256", "original_b64"}, reason)
        games = [g for g in cap["games"] if g.get("id") == game_id]
        venues = [v for v in cap["venues"] if v.get("id") == item["venue_id"]]
        kickoff_stamp = _utc(kickoff.isoformat())
        observed = _utc(item["observed_utc"])
        _need(len(games) == len(venues) == 1 and
              type(item["game_id"]) is type(game_id) and
              type(item["venue_id"]) is type(games[0].get("venueId")) and
              games[0].get("venueId") is not None and
              games[0]["venueId"] == item["venue_id"] and
              _utc(item["kickoff_utc"]) == kickoff_stamp and observed <= cutoff < kickoff_stamp and
              type(lat) in (int, float) and type(lon) in (int, float) and
              -90 <= lat <= 90 and -180 <= lon <= 180 and
              item["url"] == native.weather_url(lat, lon), reason)
        raw = _cfb_weather_original(item)
        body = _json(raw)
        units = {"time": "iso8601", "wind_speed_10m": "mp/h", "precipitation": "mm", "snowfall": "cm"}
        _need(type(body["utc_offset_seconds"]) is int and body["utc_offset_seconds"] == 0
              and body["hourly_units"] == units, reason)
        hourly = body["hourly"]
        hours = hourly["time"]
        start = kickoff.replace(minute=0, second=0, microsecond=0)
        window = [(start + timedelta(hours=i)).strftime("%Y-%m-%dT%H:00") for i in range(4)]
        _need(isinstance(hours, list) and all(hours.count(h) == 1 for h in window), reason)
        i = hours.index(window[0])
        _need(hours[i:i+4] == window, reason)
        for key in units.keys() - {"time"}:
            values = hourly[key]
            _need(isinstance(values, list) and len(values) == len(hours) and all(
                type(v) in (int, float) and math.isfinite(v) and v >= 0 for v in values[i:i+4]), reason)
        result = native.weather_values(body, kickoff)
        return result, {"source": f"weather_game_{game_id}", "provider": "open-meteo.com",
                        "sha256": item["sha256"], "observed_utc": observed, "bytes": len(raw),
                        "game_id": game_id, "venue_id": item["venue_id"], "kickoff_utc": kickoff_stamp}
    except (ValueError, TypeError, KeyError, AttributeError, OverflowError, RecursionError) as exc:
        raise ValueError(reason) from exc


def _child(spec_json, inputs_path, outputs_path):
    from models.cfb import cfb_run_it as native

    spec = RunSpec(**_json(spec_json))
    _, data, hashes, obs, intake, forecasts = _stage(spec, Path(inputs_path))
    cap = {key:_json(data[key]) for key in _ENDPOINTS}
    _need(all(isinstance(value,list) for value in cap.values()))
    _need(all(isinstance(v,dict) and ("dome" not in v or type(v["dome"]) is bool)
              for v in cap["venues"]),"CFB_VENUE_ROOF_INVALID")

    weather_receipts = {}

    def pinned_weather(lat, lon, kickoff, game_id):
        result, receipt = _forecast(native, forecasts, cap, spec.cutoff_utc, lat, lon, kickoff, game_id)
        weather_receipts[game_id] = receipt
        return {**result, "source": receipt["provider"]}

    clock = datetime.fromisoformat(spec.cutoff_utc)
    rows,projs,held,_ = native.run(intake,cap,clock,weather_fetch=pinned_weather)
    receipts = [{"source":k,"sha256":hashes[k],"observed_utc":obs[k],"bytes":len(data[k])} for k in sorted(hashes)]
    doc = native.recheck(native.to_doc(rows,projs,held,intake,clock,receipts),clock)
    receipts.extend(weather_receipts[g["cfbd_game_id"]] for g in doc["model_projections"]["games"]
                    if g["weather_source"] == "open-meteo.com")
    out = Path(outputs_path)
    out.mkdir(mode=0o700)
    _write(out/"cfb_run_it.json",_pack(doc))
    _write(out/"cfb_card.md",native.render(doc).encode())


def run_cfb_once(registry: RunRegistry, run_id: str, stage: Path, checkout: Path,
                 worker: str, *, timeout: int = 120) -> str:
    return _run_offline(registry,run_id,stage,checkout,worker,timeout,"CFB",_stage,_CHILD)


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--checkout",type=Path,required=True)
    p.add_argument("--stage",type=Path,required=True)
    p.add_argument("--run-id",required=True)
    p.add_argument("--timeout",type=int,default=120)
    a=p.parse_args(argv)
    result=run_cfb_once(RunRegistry(a.root),a.run_id,a.stage,a.checkout,"cfb-replay",timeout=a.timeout)
    print(result)
    return 0 if result in ("ACCEPTED_PAPER_REPLAY","ALREADY_ACCEPTED") else 1


if __name__=="__main__":
    raise SystemExit(main())
