"""Owner-local two-source CFB replay settlement; no provider or ledger writes."""
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
import re

from models.cfb import cfb_run_it_grade as native
from sportsedge.control_center import RunRegistry, _utc
from sportsedge.control_center_nfl_grade import Evidence, _hash, _publish, _source
from sportsedge.control_center_pipeline import (
    IntakeError, _file, _json, _need, _pack, _private, read_accepted_receipt,
)
from sportsedge.validation import espn_final_evidence

_ID = re.compile(r"[1-9][0-9]{0,11}")
_IDS = ("cfbd_game_id", "cfbd_home_id", "cfbd_away_id", "espn_event_id", "espn_home_id", "espn_away_id")


def _id(value):
    _need(type(value) in (int, str) and _ID.fullmatch(str(value)), "CFB_EXACT_PROVIDER_ID_REQUIRED")
    return str(value)


def _one_game(rows, game_id):
    _need(isinstance(rows, list) and all(isinstance(r, dict) for r in rows), "CFB_GAMES_INVALID")
    hits = [r for r in rows if str(r.get("id")) == game_id]
    _need(len(hits) == 1, "CFB_GAME_MISSING_OR_AMBIGUOUS")
    return hits[0]


def _binding(root, run_id, game_id, pin, receipt_sha, now):
    folder = root/"cfb-crosswalks"
    _private(folder)
    digest, raw = _file(folder, f"{run_id}-{game_id}.json", retain=True)
    _need(len(raw) <= 16384 and digest == pin, "CFB_CROSSWALK_DIGEST_MISMATCH")
    doc = _json(raw)
    _need(set(doc) == {"schema", "run_id", "run_receipt_sha256", "reviewed_binding"}
          and type(doc["schema"]) is int and doc["schema"] == 1 and doc["run_id"] == run_id
          and doc["run_receipt_sha256"] == receipt_sha, "CFB_CROSSWALK_RUN_MISMATCH")
    b = doc["reviewed_binding"]
    _need(set(b) == set(_IDS) | {"kickoff_utc", "reviewed_utc"}
          and all(isinstance(b[k], str) and _id(b[k]) for k in _IDS)
          and b["cfbd_game_id"] == game_id and b["cfbd_home_id"] != b["cfbd_away_id"]
          and b["espn_home_id"] != b["espn_away_id"], "CFB_CROSSWALK_BINDING_INVALID")
    tip, reviewed = _utc(b["kickoff_utc"]), _utc(b["reviewed_utc"])
    _need(reviewed < tip and datetime.fromisoformat(reviewed) <= now, "CFB_CROSSWALK_CLOCK_INVALID")
    return b, tip


def _pregame(attempt, receipt, game_id):
    inputs = attempt/"inputs"
    digest, raw = _file(inputs, "manifest.json", retain=True)
    _need(digest == receipt["inputs_sha256"], "CFB_GRADE_INPUT_DRIFT")
    file, = [f for f in _json(raw)["files"] if f["source"] == "games"]
    digest, raw = _file(inputs, file["file"], retain=True)
    _need(digest == file["sha256"].removeprefix("sha256:"), "CFB_GRADE_INPUT_DRIFT")
    return _one_game(_json(raw), game_id)


def _verify_game(game, binding, tip):
    _need((_id(game["id"]), _id(game["homeId"]), _id(game["awayId"]), _utc(game["startDate"])) ==
          (binding["cfbd_game_id"], binding["cfbd_home_id"], binding["cfbd_away_id"], tip),
          "CFB_FINAL_OR_SCHEDULE_IDENTITY_MISMATCH")


def _score(value):
    return type(value) is int and 0 <= value <= 999


def _market(row, final, periods, agree):
    if not agree:
        return "HELD_FINAL_DISAGREEMENT"
    market = row["market"]
    if market.startswith("Prop "):
        return "HELD_PROP_OUT_OF_SCOPE"
    if market.startswith("1H "):
        for side, i in (("home", 0), ("away", 1)):
            scores = final.get(side+"LineScores")
            if (not isinstance(scores, list) or not 4 <= len(scores) <= 24
                    or not all(_score(x) for x in scores) or sum(scores) != final[side+"Points"]):
                return "HELD_CFBD_PERIODS_UNVERIFIED"
            if scores[:2] != [periods[q][i] for q in ("Q1", "Q2")]:
                return "HELD_FIRST_HALF_DISAGREEMENT"
    result, reason = native.result(row, final, {})
    return result if result else "HELD_" + reason


def grade_cfb_replay(registry: RunRegistry, run_id: str, game_id: str, crosswalk_sha256: str,
                     cfbd: Evidence, espn: Evidence, *, now: datetime | None = None) -> dict:
    """Grade accepted CFB replay rows for one exact game; PAPER/0u only."""
    try:
        _need(isinstance(game_id, str) and _id(game_id), "CFB_CROSSWALK_GAME_INVALID")
        _need(isinstance(crosswalk_sha256, str) and re.fullmatch(r"[0-9a-f]{64}", crosswalk_sha256),
              "CFB_CROSSWALK_PIN_REQUIRED")
        root = registry.path.parent.resolve(strict=True)
        now = datetime.now(timezone.utc) if now is None else now
        _need(isinstance(now, datetime) and now.utcoffset() is not None, "CFB_GRADE_CLOCK_INVALID")
        receipt = read_accepted_receipt(registry, run_id, root)
        _need(receipt["sport"] == "CFB", "CFB_GRADE_WRONG_SPORT")
        stored = registry.get(run_id)
        attempt = root/run_id/str(stored["generation"])
        digest, raw = _file(attempt/"outputs", "cfb_run_it.json", retain=True)
        _need(digest == receipt["artifacts"]["cfb_run_it.json"], "CFB_GRADE_CARD_DRIFT")
        doc = _json(raw)
        binding, tip = _binding(root, run_id, game_id, crosswalk_sha256, stored["artifact_sha256"], now)
        _need(_utc(receipt["cutoff_utc"]) < tip, "CFB_GRADE_NOT_PREGAME")
        projected, = [g for g in doc["model_projections"]["games"] if _id(g["cfbd_game_id"]) == game_id]
        _need(_utc(projected["kickoff_utc"]) == tip, "CFB_GRADE_CARD_TIME_MISMATCH")
        scheduled = _pregame(attempt, receipt, game_id)
        _verify_game(scheduled, binding, tip)
        cfbd_pin, espn_pin = _source(cfbd, now, tip), _source(espn, now, tip)
        _need(cfbd_pin["sha256"] != espn_pin["sha256"], "CFB_GRADE_DUPLICATE_EVIDENCE")
        final = _one_game(_json(cfbd.raw), game_id)
        _verify_game(final, binding, tip)
        _need(final.get("completed") is True and all(_score(final.get(s)) for s in ("homePoints", "awayPoints")),
              "CFB_FINAL_NOT_VERIFIED")
        _need(all(isinstance(final[k], str) and final[k] == scheduled[k] and final[k].strip()
                  for k in ("homeTeam", "awayTeam")), "CFB_FINAL_TEAM_MISMATCH")
        proof = espn_final_evidence.inspect(espn.raw, event_id=binding["espn_event_id"], sport="CFB",
                 home_espn_id=binding["espn_home_id"], away_espn_id=binding["espn_away_id"],
                 captured_utc=espn_pin["observed_utc"], kickoff_utc=tip)
        periods = proof["candidate"]["periods"]
        agree = tuple(sum(pair[i] for pair in periods.values()) for i in (0, 1)) == (
            final["homePoints"], final["awayPoints"])
        selected = [(i, row) for i, row in enumerate(doc["card"]["rows"]) if row["game"] == projected["game"]]
        _need(all(_utc(r["kickoff_utc"]) == tip for _, r in selected), "CFB_GRADE_ROW_TIME_MISMATCH")
        grades = [{"card_row": i, "market": row["market"], "result": _market(row, final, periods, agree)}
                  for i, row in selected]
        census = dict(Counter(x["result"] for x in grades))
        graded = sum(census.get(k, 0) for k in ("W", "L", "P"))
        status = ("PAPER_REPLAY_GRADED" if graded == len(grades) else "PAPER_REPLAY_PARTIALLY_GRADED"
                  ) if graded else "PAPER_REPLAY_FINAL_HELD"
        identity = {"schema": 1, "sport": "CFB", "run_id": run_id, "cfbd_game_id": game_id,
                    "run_receipt_sha256": stored["artifact_sha256"],
                    "binding_sha256": _hash(_pack({**{k: binding[k] for k in _IDS}, "kickoff_utc": tip})),
                    "cfbd_sha256": cfbd_pin["sha256"], "espn_sha256": espn_pin["sha256"],
                    "grader_sha256": _hash(Path(native.__file__).read_bytes()),
                    "espn_parser_sha256": _hash(Path(espn_final_evidence.__file__).read_bytes()),
                    "adapter_sha256": _hash(Path(__file__).read_bytes())}
        grade_id = _hash(_pack(identity))
        out = {**identity, "grade_id": grade_id, "crosswalk_sha256": crosswalk_sha256,
               "status": status, "market_grades": grades,
               "market_census": census, "official_counted": 0, "approved_stake_u": 0,
               "cfbd_observed_utc": cfbd_pin["observed_utc"], "espn_observed_utc": espn_pin["observed_utc"]}
        folder = root/"cfb-replay-grades"
        folder.mkdir(mode=0o700, exist_ok=True)
        _private(folder)
        _publish(folder, grade_id+".json", _pack(out))
        return out
    except IntakeError:
        raise
    except (OSError, ValueError, TypeError, KeyError, AttributeError, IndexError, RuntimeError, RecursionError):
        raise IntakeError("CFB_GRADE_INPUT_OR_OUTPUT_REJECTED") from None
