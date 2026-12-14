"""Private CFB replay wrapper around the frozen native runner, no provider calls."""
from __future__ import annotations

import argparse
from datetime import datetime
from pathlib import Path

from sportsedge.control_center import RunRegistry, RunSpec, _utc
from sportsedge.control_center_cbb_worker import _read_pins, _run_offline, _write
from sportsedge.control_center_pipeline import _json, _need, _pack

_ENDPOINTS = {"games", "advanced", "team_stats", "talent", "returning", "ratings",
              "teams", "venues", "player_rushing", "player_passing", "player_receiving"}
_SOURCES = _ENDPOINTS | {"operator_lines", "cfb_context"}
_CHILD = "import sys;sys.path.insert(0,sys.argv.pop(1));from sportsedge.control_center_cfb_worker import _child;_child(*sys.argv[1:])"
_DK = ("DK", "DraftKings")


def _stage(spec, stage):
    content, data, hashes = _read_pins(spec, stage, _SOURCES, "operator_lines")
    ctx = _json(data["cfb_context"])
    _need(isinstance(ctx,dict) and set(ctx)=={"observed"} and isinstance(ctx["observed"],dict)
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
    if intake["injuries"]:
        _need(_utc(intake["injuries_reviewed_utc"])<=spec.cutoff_utc,"CFB_FUTURE_INJURY_INPUT")
    return content, data, hashes, obs, intake


def _child(spec_json, inputs_path, outputs_path):
    from models.cfb import cfb_run_it as native

    spec = RunSpec(**_json(spec_json))
    _, data, hashes, obs, intake = _stage(spec, Path(inputs_path))
    cap = {key:_json(data[key]) for key in _ENDPOINTS}
    _need(all(isinstance(value,list) for value in cap.values()))
    _need(all(isinstance(v,dict) and ("dome" not in v or type(v["dome"]) is bool)
              for v in cap["venues"]),"CFB_VENUE_ROOF_INVALID")

    def no_weather(*_args):
        raise ValueError("OFFLINE_WEATHER_NOT_PINNED")

    clock = datetime.fromisoformat(spec.cutoff_utc)
    rows,projs,held,_ = native.run(intake,cap,clock,weather_fetch=no_weather)
    receipts = [{"source":k,"sha256":hashes[k],"observed_utc":obs[k],"bytes":len(data[k])} for k in sorted(hashes)]
    doc = native.recheck(native.to_doc(rows,projs,held,intake,clock,receipts),clock)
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
