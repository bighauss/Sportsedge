"""Owner-local pinned MLB research replay, not a card or command worker."""
from collections import Counter
import csv
import io
from pathlib import Path
from tempfile import TemporaryDirectory

from models.mlb import shared_inning_sim
from sportsedge.control_center import RunSpec, _utc
from sportsedge.control_center_capture import CaptureError, check_checkout
from sportsedge.control_center_cbb_worker import _read_pins
from sportsedge.control_center_nfl_grade import _hash, _publish, _write
from sportsedge.control_center_pipeline import IntakeError, _json, _need, _pack, _private

_TABLES = {
    "games": {"game_id", "first_pitch_utc", "away", "home"},
    "pitchers": {"player_id"}, "batters": {"player_id"},
    "lineups": {"game_id", "player_id", "team", "slot"},
    "bullpen": {"team"}, "parks": {"park"}, "defense": {"team"},
    "odds": {"game_id", "market", "selection", "line", "price", "book"},
    "prop_odds": {"game_id", "market", "player_id", "line", "over_price", "under_price", "book"},
}
_CONTEXT = "mlb_context"
_DRAWS, _SEED = 128, 7


def _csv(raw, fields):
    reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
    names = reader.fieldnames or []
    _need(fields.issubset(names) and len(names) == len(set(names))
          and all(n and n == n.strip() for n in names), "MLB_CSV_HEADER_INVALID")
    rows = list(reader)
    _need(all(None not in r and None not in r.values() for r in rows), "MLB_CSV_ROW_WIDTH_INVALID")
    return rows


def _stage(spec, stage):
    _, data, hashes = _read_pins(spec, stage, set(_TABLES) | {_CONTEXT}, "odds")
    ctx = _json(data[_CONTEXT])
    _need(isinstance(ctx, dict) and set(ctx) == {"observed"} and isinstance(ctx["observed"], dict)
          and set(ctx["observed"]) == set(_TABLES), "MLB_SOURCE_CLOCK_MAP_INVALID")
    clocks = {key: _utc(value) for key, value in ctx["observed"].items()}
    _need(all(stamp <= spec.cutoff_utc for stamp in clocks.values()), "MLB_SOURCE_POST_FREEZE")
    rows = {key: _csv(data[key], fields) for key, fields in _TABLES.items()}
    _need(rows["games"] and all(_utc(row["first_pitch_utc"]) > spec.cutoff_utc for row in rows["games"]),
          "MLB_GAME_NOT_PREGAME")
    _need(all(r["book"] in ("DK", "DraftKings") for t in ("odds", "prop_odds") for r in rows[t]),
          "MLB_DRAFTKINGS_REQUIRED")
    expected = len(rows["odds"]) + 2*len(rows["prop_odds"])
    return data, hashes, clocks, expected


def _verify(report, expected):
    _need(report["schema"] == "sportsedge-mlb-shared-inning-research-v1"
          and report["state"] == "PAPER_RESEARCH_NOT_CERTIFIED"
          and type(report["official_counted"]) is int and report["official_counted"] == 0
          and type(report["approved_stake_u"]) is int and report["approved_stake_u"] == 0
          and all(report[k] is False for k in ("source_clock_verified", "no_vig_verified", "model_validated")),
          "MLB_NON_RESEARCH_OUTPUT")
    sides = report["unmatched_offers"] + [r for g in report["games"] for r in g["offers"]]
    identities = {(r["source_table"], r["source_row"], r["selection"]) for r in sides}
    _need(len(identities) == len(sides) == report["attempted_offer_sides"] == expected
          and Counter(r["status"] for r in sides) == report["offer_status_census"]
          and report["unmatched_offer_sides"] == len(report["unmatched_offers"])
          and all(type(r.get("official_counted")) is int and r["official_counted"] == 0
                  and r.get("source_authenticated") is False for r in sides), "MLB_OFFER_CENSUS_MISMATCH")


def run_mlb_research(spec: RunSpec, stage: Path, output: Path) -> dict:
    """Run only from an exact checkout and return a quote-free private receipt."""
    try:
        _need(isinstance(spec, RunSpec) and spec.sport == "MLB", "MLB_REPLAY_SPEC_REQUIRED")
        checkout = Path(__file__).resolve().parents[1]
        stage, output = Path(stage).absolute(), Path(output).absolute()
        _private(stage)
        _private(output)
        _need(not any(p.resolve().is_relative_to(checkout) for p in (stage, output)), "MLB_PRIVATE_ROOT_IN_CHECKOUT")
        attestation = check_checkout(checkout, "MLB", spec.commit_sha, spec.model_sha256)
        data, hashes, clocks, expected = _stage(spec, stage)
        with TemporaryDirectory(dir=output, prefix=".mlb-") as work:
            for name in _TABLES:
                _write(Path(work)/(name+".csv"), data[name])
            report = shared_inning_sim.run_research(work, draws=_DRAWS, seed=_SEED)
        _verify(report, expected)
        _need(attestation == check_checkout(checkout, "MLB", spec.commit_sha, spec.model_sha256),
              "MLB_CHECKOUT_DRIFT")
        metadata = {"schema": 1, "status": "MLB_PRIVATE_RESEARCH_NOT_A_CARD", "run_id": spec.run_id,
                    "commit_sha": spec.commit_sha, "model_sha256": spec.model_sha256,
                    "input_manifest_sha256": spec.inputs_sha256, "cutoff_utc": spec.cutoff_utc,
                    "inputs_sha256": hashes, "operator_observed_utc": clocks, "draws": _DRAWS, "seed": _SEED}
        raw = _pack({**metadata, "report": report})
        _publish(output, spec.run_id+".json", raw)
        return {**metadata, "result_sha256": _hash(raw), "simulated_games": report["simulated_games"],
                "attempted_offer_sides": expected, "offer_status_census": report["offer_status_census"]}
    except IntakeError:
        raise
    except (CaptureError, OSError, ValueError, TypeError, KeyError, csv.Error, RuntimeError, RecursionError):
        raise IntakeError("MLB_REPLAY_INPUT_OR_OUTPUT_REJECTED") from None
