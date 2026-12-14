"""Private native-card intake for Control Center; offline byte integrity only.

No providers, subprocesses, public issue bridge, publishing or ledger writes.
DONE means a fenced metadata receipt, not a certified recommendation.
"""
from __future__ import annotations

import base64
from collections import Counter
from dataclasses import dataclass, field
import hashlib
import json
import os
from pathlib import Path
import re
import stat

from sportsedge.control_center import RunSpec, Claim, RunRegistry, _utc


@dataclass(frozen=True)
class Pipeline:
    runner: str
    model: str
    card: str | None
    grader: str
    grade_scope: str


PIPELINES = {
    "NFL": Pipeline("models/nfl/runit_nfl.py", "models/nfl/game_model_r2/nfl_game_model.py",
                    "experimental_card.json", "models/nfl/runit_grade.py",
                    "PLAN_ONLY_REQUIRES_ESPN_PAPER_GRADE_BRIDGE"),
    "CBB": Pipeline("models/cbb/cbb_run_it.py", "models/cbb/cbbd_native_score_model.py",
                    "cbb_card.json", "models/cbb/cbbd_paper_ledger.py", "PAPER_LEDGER"),
    "CFB": Pipeline("models/cfb/cfb_run_it.py", "models/cfb/sportsedge_cfb_model.py",
                    "cfb_run_it.json", "models/cfb/cfb_run_it_grade.py", "PAPER_LEDGER"),
    "MLB": Pipeline("models/mlb/shared_inning_run.py", "models/mlb/shared_inning_sim.py",
                    None, "sportsedge/validation/mlb_statsapi_grader.py", "TWO_SOURCE_SETTLEMENT_ONLY"),
    "PGA": Pipeline("models/pga/tournament_sim.py", "models/pga/tournament_sim.py",
                    None, "models/pga/forward_eval.py", "RESEARCH_EVALUATION_ONLY"),
}
_REQUIRED = {
    "NFL": ("board", {"history"}),
    "CBB": ("dk_board", {"cbbd_ratings_adjusted", "cbbd_games", "cbbd_games_teams", "espn_scoreboard"}),
    "CFB": ("operator_lines", {"games", "team_stats", "talent", "returning", "ratings", "teams",
                               "venues", "player_rushing", "player_passing", "player_receiving"}),
}
_PAPER_NFL = "PAPER / 0u / NON_COUNTED"


class IntakeError(ValueError):
    """Fixed reason only: never include private data, paths, or runner stderr."""


def _need(ok, code="NATIVE_ARTIFACT_INVALID"):
    if not ok:
        raise IntakeError(code)


def _private(path):
    st = path.lstat()
    _need(stat.S_ISDIR(st.st_mode) and st.st_uid == os.getuid()
          and not st.st_mode & 0o077, "PRIVATE_DIRECTORY_REQUIRED")


def _file(root, name, *, retain=False):
    _need(isinstance(name, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", name),
          "FILE_NAME_INVALID")
    # Inputs are flattened into a trusted existing private attempt directory.
    fd = os.open(root/name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as f:
        st = os.fstat(f.fileno())
        _need(stat.S_ISREG(st.st_mode) and st.st_uid == os.getuid() and not st.st_mode & 0o077
              and st.st_nlink == 1, "PRIVATE_FILE_REQUIRED")
        h = hashlib.sha256()
        chunks = []
        size = 0
        for block in iter(lambda: f.read(1024*1024), b""):
            h.update(block)
            size += len(block)
            if retain:
                _need(size <= 64*1024*1024, "DOCUMENT_TOO_LARGE")
                chunks.append(block)
        return h.hexdigest(), b"".join(chunks)


def _pack(doc):
    return json.dumps(doc, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def _pairs(items):
    doc = {}
    for k, v in items:
        _need(k not in doc, "DUPLICATE_JSON_KEY")
        doc[k] = v
    return doc


def _invalid_constant(_):
    raise IntakeError("NONFINITE_JSON")


def _json(raw):
    return json.loads(raw, object_pairs_hook=_pairs, parse_constant=_invalid_constant)


def _sha(s):
    _need(isinstance(s, str) and re.fullmatch(r"(?:sha256:)?[0-9a-f]{64}", s),
          "DIGEST_INVALID")
    return s.removeprefix("sha256:")


def _zero(v):
    return type(v) in (int, float) and v == 0


def _num(n):
    return type(n) is int and n >= 0


def _paper_rows(rows):
    _need(isinstance(rows, list))
    for row in rows:
        _need(isinstance(row, dict))
        for k in ("approved_stake_u", "official_counted", "stake_u"):
            if k in row:
                _need(_zero(row[k]), "NON_PAPER_ARTIFACT")


def _receipts(rows, cutoff):
    _need(isinstance(rows, list))
    out = []
    for r in rows:
        _need(isinstance(r["source"], str) and r["source"])
        _need(_utc(r["observed_utc"]) <= cutoff, "POST_CUTOFF_RECEIPT")
        out.append((r["source"], _sha(r["sha256"])))
    return Counter(out)


def _cfb_weather_original(record):
    raw = base64.b64decode(record["original_b64"], validate=True)
    _need(hashlib.sha256(raw).hexdigest() == record["sha256"], "CFB_WEATHER_DIGEST_MISMATCH")
    return raw


def _cfb_weather_receipts(receipts, games, inputs, manifest, cutoff):
    source = "open-meteo.com"
    weather = [r for r in receipts if r["source"].startswith("weather_game_")]
    projected = [g for g in games if g.get("weather_source") == source]
    _need(len(weather) == len(projected), "CFB_WEATHER_CENSUS_MISMATCH")
    if weather:
        pinned = [f["file"] for f in manifest if f["source"] == "cfb_context"]
        _need(len(pinned) == 1, "CFB_WEATHER_CONTEXT_MISSING")
        context = _json(_file(inputs, pinned[0], retain=True)[1])
        for game in projected:
            game_id = game["cfbd_game_id"]
            rows = [r for r in weather if r["source"] == f"weather_game_{game_id}"]
            matches = [r for r in context["open_meteo"] if isinstance(r, dict) and r.get("game_id") == game_id]
            _need(len(rows) == len(matches) == 1 and
                  sum(g["cfbd_game_id"] == game_id for g in projected) == 1, "CFB_WEATHER_CENSUS_MISMATCH")
            row, original = rows[0], matches[0]
            _need(row == {"source": f"weather_game_{game_id}", "provider": source, "game_id": game_id,
                          "sha256": original["sha256"], "observed_utc": _utc(original["observed_utc"]),
                          "bytes": len(_cfb_weather_original(original)), "venue_id": original["venue_id"],
                          "kickoff_utc": _utc(game["kickoff_utc"])} and
                  row["observed_utc"] <= cutoff < row["kickoff_utc"] and
                  row["kickoff_utc"] == _utc(original["kickoff_utc"]), "CFB_WEATHER_RECEIPT_MISMATCH")
    return [r for r in receipts if not r["source"].startswith("weather_game_")]


def _verify(spec, attempt):
    pipe = PIPELINES[spec.sport]
    if spec.sport in ("MLB", "PGA"):
        from sportsedge.control_center_research_worker import verify_research_attempt
        return verify_research_attempt(spec, attempt)
    _need(pipe.card is not None, "NO_CANONICAL_CARD")
    attempt = Path(attempt)
    inputs, outputs = attempt/"inputs", attempt/"outputs"
    for p in (attempt, inputs, outputs):
        _private(p)
    h, raw = _file(inputs, "manifest.json", retain=True)
    _need(h == spec.inputs_sha256, "INPUT_MANIFEST_PIN_MISMATCH")
    doc = _json(raw)
    _need(type(doc["schema"]) is int and doc["schema"] == 1 and set(doc)=={"schema","model","files"})
    model = doc["model"]
    _need(set(model)=={"file","sha256"} and _sha(model["sha256"])==spec.model_sha256)
    actual, _ = _file(inputs, model["file"])
    _need(actual == spec.model_sha256, "MODEL_BYTES_MISMATCH")
    names = {"manifest.json", model["file"]}
    _need(len(names)==2 and isinstance(doc["files"], list))
    sources = []
    for f in doc["files"]:
        _need(set(f)=={"source","file","sha256"} and isinstance(f["source"],str)
              and f["source"] and f["file"] not in names, "SOURCE_MANIFEST_INVALID")
        names.add(f["file"])
        actual, _ = _file(inputs, f["file"])
        _need(actual == _sha(f["sha256"]), "INPUT_BYTES_MISMATCH")
        sources.append((f["source"],actual))
    snapshot, required = _REQUIRED[spec.sport]
    _need([h for s,h in sources if s==snapshot]==[spec.snapshot_sha256]
          and required.issubset({s for s,_ in sources}), "MISSING_REQUIRED_INPUT")
    if spec.sport == "CFB":
        # Exact documented conference fallback; never treat a partial league as complete.
        labels = {s for s,_ in sources}
        split = {"advanced__"+c for c in ("ACC","B12","B1G","SEC","PAC","AAC","CUSA","MAC","MWC","SBC","Ind")}
        _need("advanced" in labels or split.issubset(labels), "MISSING_REQUIRED_INPUT")
    artifacts = {}

    def read(name, *, document=True):
        sha, data = _file(outputs,name,retain=document)
        artifacts[name] = sha
        return data

    if spec.sport == "NFL":
        m = _json(read("manifest.json"))
        _need(m["status"] == _PAPER_NFL and _zero(m["config"]["approved_stake_u"]), "NON_PAPER_ARTIFACT")
        _need(_utc(m["asof_utc"])==spec.cutoff_utc and m["code_sha256"]["nfl_game_model.py"]==spec.model_sha256,
              "NATIVE_PIN_MISMATCH")
        _need(Counter(m["inputs_sha256"].items())==Counter(sources), "NATIVE_INPUT_CENSUS_MISMATCH")
        rows = [_json(line) for line in read("ledger.jsonl").splitlines()]
        _paper_rows(rows)
        _need(all(_zero(r.get("approved_stake_u")) for r in rows))
        card = _json(read(pipe.card))
        _need(card["status"]==_PAPER_NFL, "NON_PAPER_ARTIFACT")
        _paper_rows(card["plays"])
        _need(all(_zero(r.get("approved_stake_u")) for r in card["plays"]))
        _need(isinstance(card["withheld"],list))
        _need(all(_num(m[k]) for k in ("ledger_rows","card_count","experimental_card_count")))
        _need(m["ledger_rows"]==len(rows) and m["experimental_card_count"]==len(card["plays"])
              and m["card_count"]==sum(r.get("card_rank") is not None for r in rows), "NATIVE_ROW_CENSUS_MISMATCH")
    elif spec.sport == "CBB":
        card = _json(read(pipe.card))
        _need(card["schema"]=="sportsedge-cbbd-paper-card-v1" and card["sport"]=="CBB"
              and card["status"]=="CBBD_PAPER_CARD_PAPER_0U_UNVALIDATED"
              and _zero(card["approved_stake_u"]) and _zero(card["official_counted"]), "NON_PAPER_ARTIFACT")
        _need(_utc(card["freeze_utc"])==spec.cutoff_utc and card["model_code_sha256"]==spec.model_sha256,
              "NATIVE_PIN_MISMATCH")
        _need(hashlib.sha256(_pack({k:v for k,v in card.items() if k!="card_sha256"})).hexdigest()
              == card["card_sha256"], "NATIVE_CARD_DIGEST_MISMATCH")
        _need(_receipts(_json(read("receipts.json")),spec.cutoff_utc)==Counter(sources),
              "NATIVE_INPUT_CENSUS_MISMATCH")
        _paper_rows(card["rows"])
        markets = [m for r in card["rows"] for m in r["markets"]]
        _paper_rows(markets)
        _need(_num(card["priced_market_rows"]) and card["priced_market_rows"]==
              sum(m["status"]=="PRICED_PAPER" for m in markets), "NATIVE_ROW_CENSUS_MISMATCH")
        read("cbb_card.md",document=False)
    else:
        native = _json(read(pipe.card))
        card, model = native["card"],native["model_projections"]
        _need(card["schema"]=="sportsedge-cfb-run-it-card-v1" and card["eligibility"]["state"]=="RESEARCH_ONLY"
              and _zero(card["eligibility"]["official_counted"])
              and _zero(card["eligibility"]["approved_stake_u"]), "NON_PAPER_ARTIFACT")
        _need(_utc(card["run_utc"])==spec.cutoff_utc and _utc(model["run_utc"])==spec.cutoff_utc
              and _utc(card["rechecked_utc"])>=spec.cutoff_utc and model["model_file_sha256"]==spec.model_sha256,
              "NATIVE_PIN_MISMATCH")
        receipts = card["receipts"]
        if any(f["source"] == "cfb_context" for f in doc["files"]):
            receipts = _cfb_weather_receipts(receipts, model["games"], inputs, doc["files"], spec.cutoff_utc)
        _need(_receipts(receipts,spec.cutoff_utc)==Counter(sources),"NATIVE_INPUT_CENSUS_MISMATCH")
        _paper_rows(card["rows"])
        _need(isinstance(card["withheld"],list))
        read("cfb_card.md",document=False)
    return {"schema":1,"sport":spec.sport,"run_id":spec.run_id,"commit_sha":spec.commit_sha,
            "model_sha256":spec.model_sha256,"snapshot_sha256":spec.snapshot_sha256,
            "inputs_sha256":spec.inputs_sha256,"cutoff_utc":spec.cutoff_utc,
            "status":"PAPER_0U_UNVERIFIED_SOURCE","commit_status":"CALLER_PIN_NOT_ATTESTED",
            "artifacts":artifacts,
            "grade_scope":pipe.grade_scope,"grade_status":"NOT_RUN"}


def verify_attempt(spec: RunSpec, attempt: Path):
    """Read-only inspection; never authenticate provider or claim actual run commit."""
    try:
        return _verify(spec,attempt)
    except IntakeError:
        raise
    except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError):
        raise IntakeError("NATIVE_ARTIFACT_UNREADABLE") from None


def _accept(registry: RunRegistry, claim: Claim, root: Path) -> bool:
    row = registry.get(claim.run_id)
    if (not row or row["state"]!="CLAIMED" or row["generation"]!=claim.generation
            or row["worker"]!=claim.worker):
        return False
    root = Path(root)
    _private(root)
    _need(registry.path.parent.resolve()==root.resolve(),"REGISTRY_ROOT_MISMATCH")
    spec = RunSpec(**_json(row["manifest"]))
    _need(spec.run_id==claim.run_id,"RUN_ID_MISMATCH")
    parent = root/claim.run_id
    _private(parent)
    attempt = parent/str(claim.generation)
    receipt = _pack(verify_attempt(spec,attempt))
    # A stale attempt may retain its private receipt, never replace an accepted one.
    try:
        fd = os.open(attempt/"verified.json",os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    except FileExistsError:
        _, old = _file(attempt,"verified.json",retain=True)
        _need(old==receipt,"ATTEMPT_RECEIPT_CONFLICT")
    else:
        with os.fdopen(fd,"wb") as f:
            f.write(receipt)
            f.flush()
            os.fsync(f.fileno())
    return registry.complete(claim,hashlib.sha256(receipt).hexdigest())


def accept_attempt(registry: RunRegistry, claim: Claim, root: Path) -> bool:
    """Bind verified native bytes to the existing fenced claim, without publishing."""
    try:
        return _accept(registry,claim,root)
    except IntakeError:
        raise
    except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError):
        raise IntakeError("NATIVE_ARTIFACT_UNREADABLE") from None


@dataclass(frozen=True)
class OwnerCard:
    run_id: str
    receipt_sha256: str
    card_sha256: str
    card_bytes: bytes = field(repr=False)


def _read_accepted(registry: RunRegistry, run_id: str, root: Path, *, retain_card=False):
    try:
        row = registry.get(run_id)
        _need(row and row["state"]=="DONE", "NO_ACCEPTED_ARTIFACT")
        spec = RunSpec(**_json(row["manifest"]))
        _need(spec.run_id==run_id, "RUN_ID_MISMATCH")
        root = Path(root)
        _private(root)
        _need(registry.path.parent.resolve()==root.resolve(),"REGISTRY_ROOT_MISMATCH")
        parent = root/run_id
        _private(parent)
        attempt = parent/str(row["generation"])
        current = verify_attempt(spec,attempt)
        h, raw = _file(attempt,"verified.json",retain=True)
        _need(h==row["artifact_sha256"] and _pack(current)==raw,"ACCEPTED_ARTIFACT_DRIFT")
        if retain_card:
            name = PIPELINES[spec.sport].card
            _need(name is not None and name in current["artifacts"], "NO_CANONICAL_CARD")
            digest, data = _file(attempt/"outputs", name, retain=True)
            _need(digest == current["artifacts"][name], "ACCEPTED_ARTIFACT_DRIFT")
            latest = registry.get(run_id)
            _need(latest and all(latest[k] == row[k] for k in
                  ("state", "generation", "artifact_sha256", "manifest")), "ACCEPTED_ARTIFACT_DRIFT")
            return OwnerCard(run_id, h, digest, data)
        return current
    except IntakeError:
        raise
    except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError):
        raise IntakeError("NATIVE_ARTIFACT_UNREADABLE") from None



def read_accepted_receipt(registry: RunRegistry, run_id: str, root: Path):
    """Return only verified metadata, never card bytes; rehash on every read."""
    return _read_accepted(registry, run_id, root)


def prepare_owner_card(registry: RunRegistry, run_id: str, root: Path) -> OwnerCard:
    """Prepare verified bytes inside the trusted owner process, never an HTTP route.

    Does not publish or select a recipient. Delivery must separately verify the
    owner destination and preserve the run/receipt identity on retry.
    """
    return _read_accepted(registry, run_id, root, retain_card=True)
