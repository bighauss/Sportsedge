"""Owner-local PGA joint simulation replay from pinned originals. No card or live route."""
from collections import Counter
from pathlib import Path

from models.pga import market_preflight, tournament_sim
from sportsedge.control_center import RunSpec, _utc
from sportsedge.control_center_capture import CaptureError, check_checkout
from sportsedge.control_center_cbb_worker import _read_pins
from sportsedge.control_center_nfl_grade import _hash, _publish
from sportsedge.control_center_pipeline import IntakeError, _json, _need, _pack, _private

_INPUTS = {"event", "field", "odds"}
_PROJECTION = {"outright":"win_tie_fraction", "top5":"top5", "top10":"top10",
               "top20":"top20", "make_cut":"make_cut", "miss_cut":"make_cut"}
_DRAWS, _SEED = 2048, 17


def _stage(spec, stage):
    _, data, hashes = _read_pins(spec, stage, _INPUTS | {"pga_context"}, "odds")
    ctx = _json(data["pga_context"])
    _need(isinstance(ctx, dict) and set(ctx) == {"observed"} and isinstance(ctx["observed"], dict)
          and set(ctx["observed"]) == _INPUTS, "PGA_SOURCE_CLOCK_MAP_INVALID")
    clocks = {k:_utc(v) for k,v in ctx["observed"].items()}
    _need(all(v <= spec.cutoff_utc for v in clocks.values()), "PGA_SOURCE_POST_FREEZE")
    event, players, board = (_json(data[key]) for key in ("event", "field", "odds"))
    _need(isinstance(event, dict) and set(event) == {"event_id", "first_tee_utc", "rounds",
          "cut_after", "cut_size", "course_par", "common_sd"}, "PGA_EVENT_SHAPE_INVALID")
    event_id = event["event_id"]
    _need(isinstance(event_id, str) and 0 < len(event_id) <= 128 and event_id == event_id.strip()
          and event_id.isprintable(),
          "PGA_EVENT_ID_INVALID")
    start = _utc(event["first_tee_utc"])
    _need(start > spec.cutoff_utc, "PGA_EVENT_NOT_PREGAME")
    _need(type(event["rounds"]) is int and type(event["cut_size"]) is int
          and (event["cut_after"] is None or type(event["cut_after"]) is int)
          and type(event["course_par"]) is int and 60 <= event["course_par"] <= 85
          and type(event["common_sd"]) in (int,float) and 0 <= event["common_sd"] <= 20, "PGA_FORMAT_INVALID")
    _need(isinstance(players, list) and 2 <= len(players) <= 250
          and isinstance(board, list) and 0 < len(board) <= 20000, "PGA_REPLAY_SIZE_INVALID")
    ids = tournament_sim.validate_field(players, event["rounds"])
    _need(all(0 < len(i) <= 128 and i == i.strip() and i.isprintable() for i in ids), "PGA_FIELD_ID_INVALID")
    _need(all(abs(p[k]) <= 20 for p in players for k in (*tournament_sim.SG_KEYS,"round_sd")),
          "PGA_FIELD_RANGE_INVALID")
    return event, players, board, hashes, clocks


def _offer_key(row):
    # A single board is one snapshot; changes to aliases, prices and clocks
    # cannot turn another copy of a tournament proposition into a new side.
    if not isinstance(row, dict) or row.get("source") not in ("DK", "DraftKings"):
        return None
    keys = ("event_id", "player_id", "market", "side", "round")
    if not all(isinstance(row.get(k), str) for k in keys):
        return None
    return tuple(row[k] for k in keys)


def _rows(board, event, probabilities, board_observed):
    check = market_preflight.preflight(
        {**r, "market":None} if isinstance(r, dict) and not isinstance(r.get("market"), str) else r
        for r in board)
    issues = {r["index"]:r["reasons"] for r in check["blocked"]}
    counts = Counter(_offer_key(r) for r in board)
    start = _utc(event["first_tee_utc"])
    for i,row in enumerate(board):
        proposal = {"source_index":i,"offer":row,"status":"HELD","probability":None}
        if i in issues:
            yield {**proposal, "reasons":issues[i]}
            continue
        market, pid = row["market"], row["player_id"]
        try:
            row_start = _utc(row["start_utc"])
            row_capture = _utc(row["captured_utc"])
        except (TypeError, ValueError):
            yield {**proposal,"reasons":["INVALID_CLOCK"]}
            continue
        why = None
        if row["source"] not in ("DK", "DraftKings"):
            why = "DRAFTKINGS_REQUIRED"
        elif counts[_offer_key(row)] > 1 and market in _PROJECTION:
            why = "DUPLICATE_TOURNAMENT_OFFER"
        elif row["event_id"] != event["event_id"] or row_start != start:
            why = "EVENT_BINDING_MISMATCH"
        elif row_capture > board_observed:
            why = "ROW_AFTER_BOARD_OBSERVATION"
        elif pid not in probabilities:
            why = "PLAYER_NOT_IN_PINNED_FIELD"
        elif market not in _PROJECTION or row["round"] != "tournament" or row["side"] != "yes" or row["line"] != "0":
            why = "UNSUPPORTED_OFFER_SHAPE"
        elif market in ("make_cut", "miss_cut") and event["cut_after"] is None:
            why = "NO_CUT_EVENT"
        if why:
            yield {**proposal,"reasons":[why]}
        else:
            p = probabilities[pid][_PROJECTION[market]]
            yield {**proposal,"status":"RESEARCH_MODEL_ONLY","probability":1-p if market=="miss_cut" else p,"reasons":[]}


def run_pga_research(spec: RunSpec, stage: Path, output: Path):
    """Return metadata, never the board, probabilities, prices or betting selections."""
    try:
        _need(isinstance(spec, RunSpec) and spec.sport == "PGA", "PGA_REPLAY_SPEC_REQUIRED")
        stage, output = Path(stage).absolute(), Path(output).absolute()
        checkout = Path(__file__).resolve().parents[1]
        for root in (stage,output):
            _private(root)
            _need(not root.resolve().is_relative_to(checkout), "PGA_PRIVATE_ROOT_IN_CHECKOUT")
        attestation = check_checkout(checkout, "PGA", spec.commit_sha, spec.model_sha256)
        event, players, board, hashes, clocks = _stage(spec, stage)
        # Give seeded draws a stable assignment without changing pinned input bytes.
        players = sorted(players, key=lambda p: p["player_id"])
        sim = tournament_sim.simulate(players, n=_DRAWS, seed=_SEED, **{
            k:event[k] for k in ("rounds","cut_after","cut_size","course_par","common_sd")})
        results = list(_rows(board, event, sim["players"], clocks["odds"]))
        _need(attestation == check_checkout(checkout, "PGA", spec.commit_sha, spec.model_sha256),
              "PGA_CHECKOUT_DRIFT")
        meta = {"schema":1,"status":"PGA_PRIVATE_RESEARCH_NOT_A_CARD","run_id":spec.run_id,
                "commit_sha":spec.commit_sha,"model_sha256":spec.model_sha256,"cutoff_utc":spec.cutoff_utc,
                "input_manifest_sha256":spec.inputs_sha256,"inputs_sha256":hashes,
                "operator_observed_utc":clocks,"draws":_DRAWS,"seed":_SEED,"official_counted":0,
                "approved_stake_u":0,"source_authenticated":False,"attempted_sides":len(results),
                "offer_status_census":dict(Counter(r["status"] for r in results))}
        raw = _pack({**meta,"event":event,"simulator_limitations":sim["limitations"],"rows":results})
        _publish(output, spec.run_id+".json", raw)
        return {**meta,"result_sha256":_hash(raw)}
    except IntakeError:
        raise
    except (CaptureError, OSError, ValueError, TypeError, KeyError, ArithmeticError, RuntimeError):
        raise IntakeError("PGA_REPLAY_INPUT_OR_OUTPUT_REJECTED") from None
