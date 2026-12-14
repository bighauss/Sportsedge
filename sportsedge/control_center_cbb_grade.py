"""Private CBB full-game replay grades from exact CBBD and ESPN evidence."""
from collections import Counter
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import os
from pathlib import Path
import re
import stat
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


def _approved_binding(root, run_id, expected, run_receipt_sha, card, now, game_id=None):
    _need(isinstance(expected,str) and re.fullmatch(r"[0-9a-f]{64}",expected),
          "CBB_CROSSWALK_PIN_REQUIRED")
    folder = root / "cbb-crosswalks"
    _private(folder)
    if game_id is not None:
        _need(isinstance(game_id, str) and re.fullmatch(r"[1-9][0-9]{0,14}", game_id),
              "CBB_CROSSWALK_GAME_INVALID")
    filename = run_id + (("-" + game_id) if game_id is not None else "") + ".json"
    fd = os.open(folder/filename, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as f:
        st=os.fstat(f.fileno())
        _need(stat.S_ISREG(st.st_mode) and st.st_uid==os.getuid()
              and not st.st_mode&0o077 and st.st_nlink==1 and 0 < st.st_size <= 16384,
              "CBB_PRIVATE_CROSSWALK_REQUIRED")
        raw=f.read(16385)
    _need(len(raw)<=16384 and _hash(raw)==expected,"CBB_CROSSWALK_DIGEST_MISMATCH")
    doc=_json(raw)
    _need(isinstance(doc,dict) and set(doc)=={"schema","run_id","run_receipt_sha256","reviewed_binding"}
          and type(doc["schema"]) is int and doc["schema"]==1 and doc["run_id"]==run_id
          and doc["run_receipt_sha256"]==run_receipt_sha,"CBB_CROSSWALK_RUN_MISMATCH")
    b=doc["reviewed_binding"]
    ids=("cbbd_game_id","cbbd_home_id","cbbd_away_id","espn_event_id","espn_home_id","espn_away_id")
    _need(isinstance(b,dict) and set(b)==set(ids)|{"tipoff_utc","reviewed_utc"}
          and all(isinstance(b[k],str) and re.fullmatch(r"[1-9][0-9]{0,14}",b[k]) for k in ids)
          and b["cbbd_home_id"]!=b["cbbd_away_id"] and b["espn_home_id"]!=b["espn_away_id"],
          "CBB_CROSSWALK_BINDING_INVALID")
    _need(game_id is None or b["cbbd_game_id"] == game_id, "CBB_CROSSWALK_GAME_MISMATCH")
    tip,reviewed=_utc(b["tipoff_utc"]),_utc(b["reviewed_utc"])
    _need(reviewed<tip and datetime.fromisoformat(reviewed)<=now,"CBB_CROSSWALK_CLOCK_INVALID")
    hits=[r for r in card["rows"] if r["game_id"]==b["cbbd_game_id"]]
    _need(len(hits)==1 and (hits[0]["home_team_id"],hits[0]["away_team_id"],_utc(hits[0]["tipoff_utc"]))
          ==(b["cbbd_home_id"],b["cbbd_away_id"],tip),"CBB_CROSSWALK_CARD_MISMATCH")
    return GameBinding(*(b[k] for k in ("cbbd_game_id","espn_event_id","espn_home_id","espn_away_id")))


def grade_cbb_replay(registry: RunRegistry, run_id: str, binding: GameBinding,
                     provider_raw: bytes, provider_manifest: bytes, espn: Evidence,
                     *, now: datetime | None = None) -> dict:
    """Low-level trusted operator replay; dispatch must use the pinned entry point."""
    return _grade(registry,run_id,binding,provider_raw,provider_manifest,espn,now=now,pin=None)


def grade_cbb_replay_pinned(registry: RunRegistry, run_id: str, crosswalk_sha256: str,
                            provider_raw: bytes, provider_manifest: bytes, espn: Evidence,
                            *, now: datetime | None = None, game_id: str | None = None) -> dict:
    """Bind the run to the operator's exact, pre-tip private crosswalk pin."""
    _need(isinstance(crosswalk_sha256,str) and re.fullmatch(r"[0-9a-f]{64}",crosswalk_sha256),
          "CBB_CROSSWALK_PIN_REQUIRED")
    return _grade(registry,run_id,None,provider_raw,provider_manifest,espn,now=now,pin=crosswalk_sha256,game_id=game_id)


def _grade(registry,run_id,binding,provider_raw,provider_manifest,espn,*,now,pin,game_id=None):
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
        if pin is not None:
            binding = _approved_binding(root,run_id,pin,row["artifact_sha256"],card,now,game_id)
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
        if pin is not None:
            core["crosswalk_sha256"]=pin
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
