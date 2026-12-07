"""Read-only exact-head PGA #646 upstream replay, private original inputs optional.
Usage: --repo points to a checkout of the reviewed head, containing
research/pga/hero_2026. Reports only aggregates, never raw quotes.
"""
import argparse,csv,hashlib,json,sys,tempfile
from datetime import datetime,timezone
from zoneinfo import ZoneInfo
from pathlib import Path
from pga_field_devig import field_devig

FILES={
"diagnose.py":"55fe7375e1f0b17231f807da6ef82fe48e6a0c3eb9df466a1a3b36c80cc7b2f4",
"build_snapshot.py":"bf4ead13d365e6d621eaf488e7787b88662d420bf6698e3c88697b3733d201fd",
"field.py":"c4d74f0c0e1fce4e33ef70269f1fd2f76f1645eca00b1ccee6783b79ab582aa5",
"price_card.py":"9ff0b0c69168c951057d0ffc54a01bf30b0c73bd95ec64b2763b2d920243b645",
}
CAPS=("pga_lines_20261130_monday_open.csv","pga_lines_20261202_wednesday_close.csv")
PRED="hero2026_predictions_2026-12-03T042519Z.json"


def replay(repo,board_dir=None,pred_path=None):
    src=repo/"research/pga/hero_2026"
    hashes={n:hashlib.sha256((src/n).read_bytes()).hexdigest() for n in FILES}
    if hashes!=FILES: raise ValueError("not the reviewed exact source")
    sys.path.insert(0,str(repo))
    from research.pga.hero_2026 import diagnose as d,build_snapshot as b,field
    if Path(d.__file__).resolve()!=(src/"diagnose.py").resolve():
        raise ValueError("wrong source module")
    with tempfile.TemporaryDirectory() as td:
        p=Path(td)/"a.csv"
        rows=[dict(market="Top 5",capture_time_ct="2026-99-99 99:99 CT",
                   player="A",over_price="120",under_price="-140"),
              dict(market="Top 5",capture_time_ct="2099-01-01 12:00 CT",
                   player="B",over_price="120",under_price="")]
        with p.open("w",newline="") as f:
            w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
        normalized,bad=d.normalize(p,"synthetic")
        q=d.novig(normalized)
        synthetic={"invalid_or_future_clock_rows_accepted":len(normalized),
                   "opposite_placement_side_accepted":sum(r.get("side")=="under" for r in normalized),
                   "incomplete_field_normalized_share_max":max(x[0] for x in q.values())}
    future=dict(format="stroke",start_date="2027-01-01",sg=dict(total=20,rounds=4))
    past=dict(format="stroke",start_date="2026-11-01",sg=dict(total=1,rounds=4))
    synthetic["recent_form_before_poison"]=b.recent_form([past])["sg_total_per_round"]
    synthetic["recent_form_after_future_poison"]=b.recent_form([future,past])["sg_total_per_round"]
    # The helpers assume source pages were captured before event. This probe
    # demonstrates missing structural date filtering, not historical contamination.
    cards={}
    if board_dir and pred_path:
        pred=json.loads(pred_path.read_bytes())
        generated=datetime.fromisoformat(pred["generated_utc"].replace("Z","+00:00"))
        event=datetime.fromisoformat(pred["event_first_tee_utc"].replace("Z","+00:00"))
        ids=[r[3] for r in field.FIELD]
        for filename in CAPS:
            path=board_dir/filename
            rows,bad=d.normalize(path,"review")
            clocks=[datetime.strptime(r["capture_time_ct"],"%Y-%m-%d %H:%M CT")
                     .replace(tzinfo=ZoneInfo("America/Chicago")).astimezone(timezone.utc) for r in rows]
            info={"sha256":hashlib.sha256(path.read_bytes()).hexdigest(),
                  "normalized_sides":len(rows),"unparseable":len(bad),
                  "missing_utc":sum(not r["captured_utc"] for r in rows),
                  "before_forecast_generated":sum(t<generated for t in clocks),
                  "before_event_start":sum(t<event for t in clocks),
                  "latest_quote_to_forecast_hours":(generated-max(clocks)).total_seconds()/3600,
                  "field_sensitivity":{}}
            for mk,k in d.SLOTS.items():
                r=[x for x in rows if x["market"]==mk]
                if not r: continue
                q={x["player"]:x["odds_american"] for x in r}
                if len(q)!=len(r) or any(x.get("side")!="over" for x in r):
                    raise ValueError("duplicate or unsupported field quote")
                z=field_devig(ids,q,k)
                info["field_sensitivity"][mk]={kk:vv for kk,vv in z.items() if kk!="methods"}
                info["field_sensitivity"][mk]["valid_methods"]=[m for m,v in z["methods"].items() if v]
            cards[filename]=info
    return {"source_hashes":hashes,"synthetic_boundary_probes":synthetic,
            "actual_archived_board_aggregates":cards,
            "forecast_sha256":hashlib.sha256(pred_path.read_bytes()).hexdigest() if pred_path else None,
            "scope":"no outcome/ROI inference, source authenticity not independently established"}


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--repo",type=Path,required=True)
    ap.add_argument("--board-dir",type=Path)
    ap.add_argument("--prediction",type=Path)
    a=ap.parse_args()
    r=replay(a.repo.resolve(),a.board_dir,a.prediction)
    print(json.dumps(r,indent=2))
    s=r["synthetic_boundary_probes"]
    sys.exit(0 if not s["invalid_or_future_clock_rows_accepted"] and
             s["recent_form_before_poison"]==s["recent_form_after_future_poison"] else 1)
