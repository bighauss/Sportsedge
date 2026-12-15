"""Private candidate grading from two operator-normalized PGA finals."""
from datetime import datetime, timezone
import math
from pathlib import Path

from sportsedge.control_center import RunSpec, _utc
from sportsedge.control_center_nfl_grade import Evidence, _hash, _publish, _source
from sportsedge.control_center_pga_intake import _PROJECTION, _rows, _stage
from sportsedge.control_center_pipeline import IntakeError, _file, _json, _need, _pack, _private


def _token(value):
    return isinstance(value, str) and 0 < len(value) <= 128 and value == value.strip() and value.isprintable()


def _check_report(spec, replays, digest, event, field, board, hashes, clocks):
    actual, raw = _file(replays, spec.run_id+".json", retain=True)
    _need(actual == digest, "PGA_REPLAY_REPORT_DIGEST_MISMATCH")
    report = _json(raw)
    _need(report["schema"] == 1 and report["status"] == "PGA_PRIVATE_RESEARCH_NOT_A_CARD"
          and report["run_id"] == spec.run_id and report["commit_sha"] == spec.commit_sha
          and report["model_sha256"] == spec.model_sha256 and report["cutoff_utc"] == spec.cutoff_utc
          and report["input_manifest_sha256"] == spec.inputs_sha256 and report["inputs_sha256"] == hashes
          and report["operator_observed_utc"] == clocks and report["event"] == event
          and report["source_authenticated"] is False
          and type(report["official_counted"]) is int and report["official_counted"] == 0
          and type(report["approved_stake_u"]) is int and report["approved_stake_u"] == 0,
          "PGA_REPLAY_PIN_MISMATCH")
    # Re-run eligibility without regenerating forecasts. Verify the full original
    # offer, including its exact price/market/clock, and retain the original hold.
    dummy = {p["player_id"]:{key:0.5 for key in _PROJECTION.values()} for p in field}
    expected = list(_rows(board,event,dummy,clocks["odds"]))
    actual_rows = report["rows"]
    _need(isinstance(actual_rows,list) and len(actual_rows) == len(expected) == report["attempted_sides"],
          "PGA_OFFER_BINDING_MISMATCH")
    keys = ("source_index","offer","status","reasons")
    for a,b in zip(actual_rows, expected):
        _need(all(_pack(a[k]) == _pack(b[k]) for k in keys), "PGA_OFFER_BINDING_MISMATCH")
        p = a.get("probability")
        if b["status"] == "RESEARCH_MODEL_ONLY":
            _need(type(p) in (float,int) and math.isfinite(p) and 0 <= p <= 1, "PGA_PROBABILITY_INVALID")
        else:
            _need(p is None, "PGA_HELD_ROW_HAS_PROBABILITY")
    return actual_rows


def _crosswalk(spec, approval, now, event, canonical):
    pin = _source(approval, now, "")
    x = _json(approval.raw)
    _need(set(x) == {"run_id","event_id","first_tee_utc","providers"} and x["run_id"] == spec.run_id
          and x["event_id"] == event["event_id"] and _utc(x["first_tee_utc"]) == _utc(event["first_tee_utc"])
          and pin["observed_utc"] <= spec.cutoff_utc, "PGA_APPROVAL_MISMATCH")
    providers = x["providers"]
    _need(isinstance(providers,dict) and len(providers) == 2
          and len({p.casefold() for p in providers}) == 2, "PGA_TWO_DISTINCT_PROVIDERS_REQUIRED")
    for name, mapping in providers.items():
        _need(_token(name) and isinstance(mapping,dict) and set(mapping) == {"event_id","players"}
              and _token(mapping["event_id"]), "PGA_PROVIDER_BINDING_INVALID")
        ids = mapping["players"]
        _need(isinstance(ids,dict) and set(ids) == canonical and all(_token(i) for i in ids.values())
              and len(set(ids.values())) == len(canonical), "PGA_PLAYER_CROSSWALK_INVALID")
    return pin, providers


def _final(evidence, now, event, providers):
    start = _utc(event["first_tee_utc"])
    pin = _source(evidence,now,start)
    r = _json(evidence.raw)
    _need(set(r) == {"provider","event_id","first_tee_utc","final_utc","status","format","field_complete","rounds","players"}
          and r["provider"] in providers and r["event_id"] == providers[r["provider"]]["event_id"]
          and _utc(r["first_tee_utc"]) == start and r["status"] == "FINAL"
          and r["format"] == "STROKE_PLAY" and r["field_complete"] is True
          and type(r["rounds"]) is int and r["rounds"] == event["rounds"], "PGA_FINAL_EVENT_MISMATCH")
    _need(start < _utc(r["final_utc"]) <= pin["observed_utc"], "PGA_FINAL_OBSERVED_TOO_EARLY")
    reverse = {v:k for k,v in providers[r["provider"]]["players"].items()}
    _need(isinstance(r["players"],list) and len(r["players"]) == len(reverse), "PGA_RESULT_FIELD_INCOMPLETE")
    # This normalizer only supports full 18-hole stroke-play rounds.
    minimum_strokes = 18 * r["rounds"]
    final = {}
    for p in r["players"]:
        _need(isinstance(p,dict) and set(p) == {"player_id","status","strokes"}
              and p["player_id"] in reverse, "PGA_RESULT_PLAYER_INVALID")
        id_ = reverse[p["player_id"]]
        _need(id_ not in final, "PGA_DUPLICATE_RESULT_PLAYER")
        status, strokes = p["status"],p["strokes"]
        _need((status == "FINISHED" and type(strokes) is int and minimum_strokes <= strokes <= 1000)
              or (status in ("CUT","WD","DQ","DNS") and strokes is None), "PGA_RESULT_STATUS_INVALID")
        _need(status != "CUT" or event["cut_after"] is not None, "PGA_CUT_STATUS_IN_NO_CUT_EVENT")
        final[id_] = (status,strokes)
    _need(any(v[0] == "FINISHED" for v in final.values()), "PGA_NO_FINISHERS")
    return r["provider"],pin,final


def _grade(row, final, scores):
    if row["status"] != "RESEARCH_MODEL_ONLY":
        return "HELD","PGA_REPLAY_ROW_HELD"
    offer = row["offer"]
    market = offer.get("market")
    if not isinstance(market, str) or market not in _PROJECTION:
        return "HELD","PGA_UNSUPPORTED_SETTLEMENT_MARKET"
    status, strokes = final[offer["player_id"]]
    if status in ("WD","DQ","DNS"):
        return "HELD","PGA_PARTICIPATION_RULE_UNVERIFIED"
    if market in ("make_cut","miss_cut"):
        return ("W" if (status == "FINISHED") == (market == "make_cut") else "L"),None
    if status == "CUT":
        return "L",None
    if market == "outright":
        if strokes > scores[0]:
            return "L",None
        if scores.count(strokes) > 1:
            return "HELD","PLAYOFF_WINNER_UNVERIFIED"
        return "W",None
    top = int(market[3:])
    better = sum(s < strokes for s in scores)
    if better >= top:
        return "L",None
    if better + scores.count(strokes) > top:
        return "HELD","DEAD_HEAT_RULE_UNVERIFIED"
    return "W",None


def grade_pga_replay(spec: RunSpec, stage: Path, replays: Path, output: Path, report_sha: str,
                     approval: Evidence, finals: list[Evidence], *, now=None):
    """Check exact replay, signed-off identities and normalized agreement, not provider authentication."""
    try:
        _need(isinstance(spec,RunSpec) and spec.sport == "PGA", "PGA_REPLAY_SPEC_REQUIRED")
        stage,replays,output = (Path(p).absolute() for p in (stage,replays,output))
        checkout = Path(__file__).resolve().parents[1]
        for root in (stage,replays,output):
            _private(root)
            _need(not root.resolve().is_relative_to(checkout), "PGA_PRIVATE_ROOT_IN_CHECKOUT")
        now = datetime.now(timezone.utc) if now is None else now
        _need(isinstance(now,datetime) and now.utcoffset() is not None, "PGA_GRADE_CLOCK_INVALID")
        event,field,board,hashes,clocks = _stage(spec,stage)
        original = _check_report(spec,replays,report_sha,event,field,board,hashes,clocks)
        approval_pin,providers = _crosswalk(spec,approval,now,event,{p["player_id"] for p in field})
        _need(isinstance(finals,list) and len(finals)==2, "PGA_TWO_FINALS_REQUIRED")
        first,second = sorted((_final(ev,now,event,providers) for ev in finals),key=lambda x:x[0])
        _need(first[0] != second[0] and first[1]["sha256"] != second[1]["sha256"],
              "PGA_TWO_DISTINCT_FINALS_REQUIRED")
        _need(first[2] == second[2], "PGA_FINALS_DISAGREE")
        matched = first[2]
        scores = sorted(strokes for status,strokes in matched.values() if status == "FINISHED")
        settled = []
        for row in original:
            # Apply tournament eligibility before assigning a binary outcome.
            # In this full-round format, the research rules require 36 holes.
            if row["status"] == "RESEARCH_MODEL_ONLY" and event["rounds"] < 2:
                result,reason = "HELD","PGA_MINIMUM_HOLES_NOT_MET"
            else:
                result,reason = _grade(row,matched,scores)
            settled.append({"source_index":row["source_index"],"result":result,"reason":reason})
        identity = {"schema":1,"run_id":spec.run_id,"replay_sha256":report_sha,
                    "approval_sha256":approval_pin["sha256"],"finals_sha256":{f[0]:f[1]["sha256"] for f in (first,second)},
                    "settlement_adapter_sha256":_hash(Path(__file__).read_bytes())}
        gid = _hash(_pack(identity))
        result = {**identity,"grade_id":gid,"grade_status":"NORMALIZED_PRIVATE_PAPER_NOT_CERTIFIED",
                  "attempted_sides":len(settled),"graded_sides":sum(r["result"]!="HELD" for r in settled),
                  "official_counted":0,"approved_stake_u":0,"source_authenticated":False}
        raw = _pack({**result,"evidence":{"approval":approval_pin,"finals":{f[0]:f[1] for f in (first,second)}},
                     "rows":settled})
        _publish(output,gid+".json",raw)
        return {**result,"grade_sha256":_hash(raw)}
    except IntakeError:
        raise
    except (OSError,ValueError,TypeError,KeyError,ArithmeticError,RuntimeError):
        raise IntakeError("PGA_GRADE_INPUT_REJECTED") from None
