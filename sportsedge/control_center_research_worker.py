"""Owner-local fenced worker for MLB and PGA private research reports."""
import argparse
from pathlib import Path

from sportsedge.control_center import RunRegistry, RunSpec
from sportsedge.control_center_cbb_worker import _read_pins, _run_offline
from sportsedge.control_center_mlb_grade import _pinned_report
from sportsedge.control_center_mlb_intake import _CONTEXT, _TABLES, run_mlb_research
from sportsedge.control_center_pga_grade import _check_report
from sportsedge.control_center_pga_intake import _INPUTS, _stage as pga_stage, run_pga_research
from sportsedge.control_center_pipeline import _file, _json, _need, _private

_CHILD = (
    "import sys;sys.path.insert(0,sys.argv.pop(1));"
    "from sportsedge.control_center_research_worker import _child;_child(*sys.argv[1:])"
)
_RUN = {"MLB":run_mlb_research,"PGA":run_pga_research}
_SOURCES = {"MLB":set(_TABLES) | {_CONTEXT},"PGA":_INPUTS | {"pga_context"}}


def _stage(spec, stage):
    return _read_pins(spec, stage, _SOURCES[spec.sport], "odds")


def _child(spec_json, inputs, output):
    spec = RunSpec(**_json(spec_json))
    target = Path(output)
    target.mkdir(mode=0o700)
    _RUN[spec.sport](spec,Path(inputs),target)


def verify_research_attempt(spec, attempt):
    root = Path(attempt)
    inputs, outputs = root/"inputs", root/"outputs"
    for p in (root,inputs,outputs):
        _private(p)
    name = spec.run_id+".json"
    sha, _ = _file(outputs,name,retain=True)
    if spec.sport == "MLB":
        _pinned_report(spec,inputs,outputs,sha)
        scope = "RESEARCH_GAME_SETTLEMENT_CANDIDATE"
    else:
        event,field,board,hashes,clocks = pga_stage(spec,inputs)
        _check_report(spec,outputs,sha,event,field,board,hashes,clocks)
        scope = "RESEARCH_NORMALIZED_SETTLEMENT_CANDIDATE"
    latest, _ = _file(outputs,name,retain=True)
    _need(latest == sha, "RESEARCH_REPORT_CHANGED_DURING_VERIFICATION")
    return {"schema":1,"sport":spec.sport,"run_id":spec.run_id,"commit_sha":spec.commit_sha,
            "model_sha256":spec.model_sha256,"snapshot_sha256":spec.snapshot_sha256,
            "inputs_sha256":spec.inputs_sha256,"cutoff_utc":spec.cutoff_utc,
            "status":"PAPER_0U_RESEARCH_NOT_A_CARD","commit_status":"CALLER_PIN_NOT_ATTESTED",
            "artifacts":{name:sha},"grade_scope":scope,"grade_status":"NOT_RUN"}


def run_research_once(registry, run_id, stage, checkout, worker, *, timeout=120):
    row = registry.get(run_id)
    if not row:
        return "RUN_NOT_FOUND"
    sport = RunSpec(**_json(row["manifest"])).sport
    if sport not in _RUN:
        return "RUN_NOT_SUPPORTED"
    return _run_offline(registry,run_id,stage,checkout,worker,timeout,sport,_stage,_CHILD)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root",type=Path,required=True)
    parser.add_argument("--checkout",type=Path,required=True)
    parser.add_argument("--stage",type=Path,required=True)
    parser.add_argument("--run-id",required=True)
    parser.add_argument("--timeout",type=int,default=120)
    args = parser.parse_args(argv)
    status = run_research_once(RunRegistry(args.root),args.run_id,args.stage,args.checkout,
                               "mlb-pga-research",timeout=args.timeout)
    print(status)
    return 0 if status in ("ALREADY_ACCEPTED","ACCEPTED_PAPER_REPLAY") else 1


if __name__ == "__main__":
    raise SystemExit(main())
