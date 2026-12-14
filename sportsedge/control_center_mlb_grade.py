"""Grade one game in a private MLB research replay; never writes a counted ledger."""
from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

from sportsedge.control_center import RunSpec, _utc
from sportsedge.control_center_mlb_intake import _TABLES, _csv, _stage, _verify, shared_inning_sim
from sportsedge.control_center_nfl_grade import Evidence, _hash, _publish, _source
from sportsedge.control_center_pipeline import IntakeError, _file, _json, _need, _pack, _private
from sportsedge.validation import espn_final_evidence as E, mlb_statsapi_grader as M, paper_ledger

_CROSSWALK = {"espn_event_id", "game_pk", "espn_home_id", "espn_away_id", "mlb_home_id", "mlb_away_id",
              "run_id", "game_id", "away", "home", "first_pitch_utc"}


def _identity(offer):
    return tuple(offer[k] for k in ("source_table", "source_row", "game_id", "market", "selection",
                                    "line", "book", "player_id", "price"))


def _pinned_report(spec, stage, replays, report_sha):
    data, hashes, clocks, expected = _stage(spec, stage)
    digest, raw = _file(replays, spec.run_id+".json", retain=True)
    _need(digest == report_sha, "MLB_REPLAY_REPORT_DIGEST_MISMATCH")
    doc = _json(raw)
    _need(doc["status"] == "MLB_PRIVATE_RESEARCH_NOT_A_CARD" and doc["schema"] == 1
          and doc["run_id"] == spec.run_id and doc["cutoff_utc"] == spec.cutoff_utc
          and doc["commit_sha"] == spec.commit_sha and doc["model_sha256"] == spec.model_sha256
          and doc["input_manifest_sha256"] == spec.inputs_sha256 and doc["inputs_sha256"] == hashes
          and doc["operator_observed_utc"] == clocks, "MLB_REPLAY_PIN_MISMATCH")
    report = doc["report"]
    _verify(report, expected)
    source = {key: [{k: v.strip() for k, v in row.items()} for row in _csv(data[key], _TABLES[key])]
              for key in ("odds", "prop_odds")}
    observed = report["unmatched_offers"] + [r for g in report["games"] for r in g["offers"]]
    _need(Counter(map(_identity, shared_inning_sim._offer_sides(source))) == Counter(map(_identity, observed)),
          "MLB_OFFER_BINDING_MISMATCH")
    for game in report["games"]:
        _need(all(o["game_id"] == game["game_id"] for o in game["offers"]), "MLB_OFFER_BINDING_MISMATCH")
    return report, _csv(data["games"], _TABLES["games"])


def _market(row):
    market, side = row["market"], row["selection"]
    out = {"market": market, "side": side}
    if market in {"TT_AWAY", "TT_HOME"}:
        out.update(market="TEAM_TOTAL", team=market[3:].lower())
    elif market == "NRFI":
        _need(side in {"nrfi", "yrfi"}, "MLB_MARKET_SIDE_INVALID")
        return {"market": side.upper()}
    elif market == "INNING_1_TOTAL":
        out.update(market="INNING_TOTAL", inning=1)
    elif market not in {"ML", "RL", "TOTAL", "F5_ML", "F5_TOTAL"}:
        return None
    if market not in {"ML", "F5_ML"}:
        # Never equate a string slightly off a whole/half run to a push.
        line = Decimal(row["line"])
        if not line.is_finite() or abs(line) > 1000 or line % Decimal("0.5"):
            return None
        out["line"] = float(line)
    return out


def _row_grade(row, espn, stats, crosswalk):
    if row["source_table"] != "odds" or row["player_id"] is not None:
        return "HELD", "MLB_PLAYER_BINDING_REQUIRED"
    if row["status"] != "RESEARCH_RAW_EV_ONLY":
        return "HELD", "MLB_PRICING_ROW_HELD"
    market = _market(row)
    if market is None:
        return "HELD", "MLB_MARKET_NOT_SUPPORTED"
    innings = M.espn_innings(espn["candidate"])
    n = 5 if market["market"].startswith("F5_") else 1 if market["market"] in {
        "YRFI", "NRFI", "INNING_TOTAL"} else 0
    if n and innings[:n] != stats["innings"][:n]:
        return "HELD", "MLB_PERIOD_DISAGREES"
    result = M.two_source_game(market, espn, stats, crosswalk)
    if result["result"] in {"W", "L", "P", "VOID"}:
        return result["result"], result["reason"]
    reason = result["reason"] or "MLB_UNGRADED"
    return "HELD", reason.split(":")[0]


def grade_mlb_replay(spec: RunSpec, stage: Path, replays: Path, output: Path, report_sha: str,
                     approval: Evidence, espn: Evidence, statsapi: Evidence, *, now=None):
    """Verify original private inputs and grade one explicitly bound game using retained finals."""
    try:
        _need(isinstance(spec, RunSpec) and spec.sport == "MLB", "MLB_REPLAY_SPEC_REQUIRED")
        stage, replays, output = (Path(p).absolute() for p in (stage, replays, output))
        checkout = Path(__file__).resolve().parents[1]
        for root in (stage, replays, output):
            _private(root)
            _need(not root.resolve().is_relative_to(checkout), "MLB_PRIVATE_ROOT_IN_CHECKOUT")
        now = datetime.now(timezone.utc) if now is None else now
        _need(isinstance(now, datetime) and now.utcoffset() is not None, "MLB_GRADE_CLOCK_INVALID")
        pin = _source(approval, now, "")
        x = _json(approval.raw)
        _need(isinstance(x, dict) and set(x) == _CROSSWALK and x["run_id"] == spec.run_id
              and pin["observed_utc"] <= spec.cutoff_utc, "MLB_APPROVAL_MISMATCH")
        report, schedule = _pinned_report(spec, stage, replays, report_sha)
        matches = [r for r in schedule if r["game_id"] == x["game_id"]]
        _need(len(matches) == 1 and all(matches[0][k] == x[k] for k in ("home", "away"))
              and matches[0]["home"] != matches[0]["away"]
              and _utc(matches[0]["first_pitch_utc"]) == _utc(x["first_pitch_utc"]), "MLB_GAME_BINDING_MISMATCH")
        games = [g for g in report["games"] if g["game_id"] == x["game_id"]]
        _need(len(games) == 1 and games[0]["status"] == "SIMULATED_RESEARCH", "MLB_GAME_NOT_REPLAYED")
        start = _utc(x["first_pitch_utc"])
        e_pin, s_pin = _source(espn, now, start), _source(statsapi, now, start)
        e = E.inspect(espn.raw, event_id=x["espn_event_id"], sport="MLB", home_espn_id=x["espn_home_id"],
                      away_espn_id=x["espn_away_id"], captured_utc=e_pin["observed_utc"], kickoff_utc=start)
        s = M.inspect_statsapi(statsapi.raw, game_pk=x["game_pk"], observed_utc=s_pin["observed_utc"])
        _need(_utc(s["start_utc"]) == start and M._identity(e, s, x) is None, "MLB_SOURCE_BINDING_MISMATCH")
        _need(s["status"] == "FINAL", "MLB_STATSAPI_FINAL_REQUIRED")
        inns = M.espn_innings(e["candidate"])
        _need([sum(p[i] or 0 for p in inns) for i in (0, 1)] == s["final"], "MLB_FINAL_SCORE_DISAGREES")
        results = []
        for offer in games[0]["offers"]:
            result, reason = _row_grade(offer, e, s, x)
            results.append({"source_table": offer["source_table"], "source_row": offer["source_row"],
                            "selection": offer["selection"], "result": result, "reason": reason})
        identity = {"schema": 1, "run_id": spec.run_id, "replay_sha256": report_sha, "game_id": x["game_id"],
                    "crosswalk": pin["sha256"], "espn": espn.sha256, "statsapi": statsapi.sha256,
                    "settlement_adapter_sha256": _hash(Path(__file__).read_bytes()),
                    "grader_sha256": _hash(Path(M.__file__).read_bytes()),
                    "espn_parser_sha256": _hash(Path(E.__file__).read_bytes())}
        grade_id = _hash(_pack(identity))
        meta = {**identity, "grade_id": grade_id, "grade_status": "PRIVATE_PAPER_REPLAY_NOT_CERTIFIED",
                "official_counted": 0, "approved_stake_u": 0, "source_authenticated": False,
                "attempted_sides": len(results), "graded_sides": sum(r["result"] != "HELD" for r in results)}
        raw = _pack({**meta, "evidence": {"crosswalk": pin, "espn": e_pin, "statsapi": s_pin}, "rows": results})
        _publish(output, grade_id+".json", raw)
        return {**meta, "grade_sha256": _hash(raw)}
    except IntakeError:
        raise
    except (OSError, ValueError, TypeError, KeyError, IndexError, ArithmeticError, RuntimeError,
            E.Reject, M.Reject, paper_ledger.Blocked):
        raise IntakeError("MLB_GRADE_INPUT_REJECTED") from None
