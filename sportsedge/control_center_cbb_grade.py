"""Private CBB full-game replay grades from exact CBBD and ESPN evidence."""
from collections import Counter
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

from sportsedge.control_center import RunRegistry, _utc
from sportsedge.control_center_nfl_grade import Evidence, _hash, _publish, _source, _write
from sportsedge.control_center_pipeline import (
    IntakeError, _file, _json, _need, _pack, _private, read_accepted_receipt,
)
from sportsedge.validation import espn_final_evidence, paper_ledger


@dataclass(frozen=True)
class GameBinding:
    """Operator-verified exact CBBD-to-ESPN crosswalk, never a name guess."""
    cbbd_game_id: str
    espn_event_id: str
    espn_home_id: str
    espn_away_id: str


def grade_cbb_replay(registry: RunRegistry, run_id: str, binding: GameBinding,
                     provider_raw: bytes, provider_manifest: bytes, espn: Evidence,
                     *, now: datetime | None = None) -> dict:
    """Grade one matched game from the accepted canonical card, no ledger write."""
    try:
        # Bootstrap the canonical runner's local model-module imports.
        from models.cbb import cbb_run_it as native
        from cbbd_prospective_capture import finals_from_capture

        root = registry.path.parent.resolve(strict=True)
        now = datetime.now(timezone.utc) if now is None else now
        _need(isinstance(now,datetime) and now.utcoffset() is not None, "CBB_GRADE_CLOCK_INVALID")
        receipt = read_accepted_receipt(registry, run_id, root)
        _need(receipt["sport"]=="CBB", "CBB_GRADE_WRONG_SPORT")
        row=registry.get(run_id)
        generation=root/run_id/str(row["generation"])/"outputs"
        digest, raw_card=_file(generation,"cbb_card.json",retain=True)
        _need(digest==receipt["artifacts"]["cbb_card.json"],"CBB_GRADE_CARD_DRIFT")
        card=_json(raw_card)
        card_rows=[r for r in card["rows"] if r["game_id"]==binding.cbbd_game_id]
        _need(len(card_rows)==1,"CBB_GRADE_EXACT_GAME_REQUIRED")
        selected=card_rows[0]
        tip=_utc(selected["tipoff_utc"])
        _need(isinstance(provider_manifest, bytes) and 0 < len(provider_manifest) <= 65536)
        manifest=_json(provider_manifest)
        _need(manifest.get("credential_persisted") is False)
        cb=_source(Evidence(provider_raw,manifest["source_sha256"],manifest["local_observed_utc"]),now,tip)
        ep=_source(espn,now,tip)
        proof=espn_final_evidence.inspect(espn.raw,event_id=binding.espn_event_id,sport="CBB",
                                           home_espn_id=binding.espn_home_id,away_espn_id=binding.espn_away_id,
                                           captured_utc=ep["observed_utc"],kickoff_utc=tip)
        periods=proof["candidate"]["periods"].values()
        hp,ap=(sum(s[i] for s in periods) for i in (0,1))
        grade_root=root/"cbb-replay-grades"
        grade_root.mkdir(mode=0o700,exist_ok=True)
        _private(grade_root)
        with TemporaryDirectory(dir=grade_root,prefix=".scratch-") as tmp:
            d=Path(tmp); raw=d/"games.json"; man=d/"manifest.json"; derived=d/"finals.json"
            _write(raw,provider_raw); _write(man,provider_manifest)
            finals_from_capture(raw,man,output_path=derived)
            # Scope to exactly one accepted card row before invoking the existing
            # second-source match; same-score nearby games cannot confirm it.
            outputs, meta=native.LG.final_entries(
                _json(derived.read_bytes()),raw,man,
                second_source=[{"event_id":binding.espn_event_id,"start_utc":datetime.fromisoformat(tip),
                                "completed":True,"home":hp,"away":ap}],
            )([{"kind":"CARD_FROZEN","payload":{**card,"rows":[selected]}}],now)
        counts=dict(Counter(g["paper_result"] for _,p in outputs for g in p["grades"]))
        core={"schema":2,"run_receipt_sha256":row["artifact_sha256"],"run_id":run_id,
              "binding_sha256":_hash(_pack(asdict(binding))),"cbbd_sha256":cb["sha256"],
              "espn_sha256":ep["sha256"],"grader_sha256":_hash(Path(native.LG.__file__).read_bytes()),
              "adapter_sha256":_hash(Path(__file__).read_bytes())}
        grade_id=_hash(_pack(core))
        result={**core,"grade_id":grade_id,
                "status":"PAPER_REPLAY_GRADED" if outputs else "PAPER_REPLAY_FINAL_HELD",
                "settlement_census":meta["census"],"market_census":counts,
                "market_grades":[g for _, p in outputs for g in p["grades"]],
                "cbbd_observed_utc":cb["observed_utc"],"espn_observed_utc":ep["observed_utc"],
                "official_counted":0,"approved_stake_u":0}
        _publish(grade_root,grade_id+".json",_pack(result))
        return result
    except IntakeError:
        raise
    except (OSError,ValueError,TypeError,KeyError,AttributeError,IndexError,RuntimeError):
        raise IntakeError("CBB_GRADE_INPUT_OR_OUTPUT_REJECTED") from None
