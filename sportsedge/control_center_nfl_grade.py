"""Private two-source settlement receipt for an accepted NFL experimental replay."""
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import fcntl
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory

from models.nfl import runit_grade
from sportsedge.control_center import RunRegistry, _utc
from sportsedge.control_center_pipeline import IntakeError, _file, _need, _pack, _private, read_accepted_receipt
from sportsedge.validation import espn_paper_grade_bridge, paper_ledger


@dataclass(frozen=True)
class Evidence:
    raw: bytes
    sha256: str
    observed_utc: str


def _hash(raw):
    return hashlib.sha256(raw).hexdigest()


def _source(evidence, now, cutoff):
    _need(isinstance(evidence, Evidence) and isinstance(evidence.raw, bytes)
          and 0 < len(evidence.raw) <= paper_ledger.MAX_EVIDENCE_BYTES
          and _hash(evidence.raw) == evidence.sha256, "REPLAY_GRADE_EVIDENCE_INVALID")
    clock = _utc(evidence.observed_utc)
    _need(datetime.fromisoformat(clock.replace("Z", "+00:00")) <= now, "REPLAY_GRADE_FUTURE_EVIDENCE")
    _need(clock > cutoff, "REPLAY_GRADE_PRE_CUTOFF_EVIDENCE")
    return {"sha256": evidence.sha256, "observed_utc": clock}


def _write(path, raw):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(raw)


def _publish(directory, name, raw):
    # Publish one complete immutable receipt atomically, never overwriting.
    fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        with NamedTemporaryFile(dir=directory, delete=False) as f:
            temp = Path(f.name)
            try:
                f.write(raw)
                f.flush()
                os.fsync(f.fileno())
                try:
                    os.link(temp, directory / name, follow_symlinks=False)
                except FileExistsError:
                    _, old = _file(directory, name, retain=True)
                    _need(old == raw, "REPLAY_GRADE_RECEIPT_DRIFT")
            finally:
                temp.unlink()
        os.fsync(fd)
    finally:
        os.close(fd)


def grade_nfl_replay(registry: RunRegistry, run_id: str, games: Evidence,
                     summaries: list[Evidence], *, now: datetime | None = None):
    """Use already-retained ESPN/nflverse originals; no fetch, enrollment or grading of props."""
    try:
        root = registry.path.parent.resolve(strict=True)
        now = datetime.now(timezone.utc) if now is None else now
        _need(isinstance(now, datetime) and now.utcoffset() is not None, "REPLAY_GRADE_CLOCK_INVALID")
        verified = read_accepted_receipt(registry, run_id, root)
        _need(verified.get("sport") == "NFL", "REPLAY_GRADE_SPORT_UNSUPPORTED")
        row = registry.get(run_id)
        _need(isinstance(summaries, list) and 0 < len(summaries) <= 32,
              "REPLAY_GRADE_ESPN_REQUIRED")
        cutoff = _utc(verified.get("cutoff_utc") or json.loads(row["manifest"])["cutoff_utc"])
        game_pin = _source(games, now, cutoff)
        finals = sorted(((_source(e, now, cutoff), e) for e in summaries),
                        key=lambda item: (item[0]["sha256"], item[0]["observed_utc"]))
        _need(len({p["sha256"] for p, _ in finals}) == len(finals),
              "REPLAY_GRADE_DUPLICATE_EVIDENCE")
        identity = {"schema": 2,"run_id":run_id,"run_receipt_sha256":row["artifact_sha256"],
                    "stream":"experimental","nflverse":game_pin,"espn":[p for p,_ in finals]}
        identity["plan_builder_sha256"] = _hash(Path(runit_grade.__file__).read_bytes())
        # A grade receipt is keyed by original bytes; an observation stamp is
        # evidence metadata, not a route to a different grade of those bytes.
        grade_id = _hash(_pack({
            **identity, "nflverse": game_pin["sha256"],
            "espn": [pin["sha256"] for pin, _ in finals],
        }))
        output = root / run_id / str(row["generation"]) / "outputs"
        grade_root = root / "nfl-replay-grades"
        grade_root.mkdir(mode=0o700, exist_ok=True)
        _private(grade_root)
        with TemporaryDirectory(dir=grade_root, prefix=".scratch-") as tmp:
            work = Path(tmp)
            frozen = work / "run"
            frozen.mkdir(mode=0o700)
            for name in ("manifest.json", "experimental_card.json"):
                digest, original = _file(output, name, retain=True)
                _need(digest == verified["artifacts"][name], "REPLAY_GRADE_ARTIFACT_DRIFT")
                _write(frozen / name, original)
            _, rows = runit_grade.export_csv(frozen, "experimental")
            counts = {}
            if rows:
                g = work / "nflverse.csv"
                _write(g, games.raw)
                inputs = []
                for i, (pin, evidence) in enumerate(finals):
                    p = work / f"espn-{i}.json"
                    _write(p, evidence.raw)
                    inputs.append((p, pin["observed_utc"]))
                plan = runit_grade.prepare(frozen, "experimental", (g, game_pin["observed_utc"]),
                                           inputs, work / "plan")
                result = espn_paper_grade_bridge.dry_run(plan, now=now)
                counts = result["results"]
                _need(sum(counts.values()) == len(rows), "REPLAY_GRADE_DENOMINATOR_MISMATCH")
        settled = sum(counts.get(k, 0) for k in ("W", "L", "P"))
        status = ("NO_EXPERIMENTAL_ROWS" if not rows else
                  "PAPER_REPLAY_GRADED" if settled == len(rows) else "PAPER_REPLAY_HAS_UNSETTLED_ROWS")
        result = {**identity, "grade_id":grade_id, "status":status,
                  "rows":len(rows),"settled":settled,"counts":counts,
                  "official_counted":0,"approved_stake_u":0}
        _publish(grade_root, grade_id + ".json", _pack(result))
        return result
    except IntakeError:
        raise
    except (OSError, TypeError, ValueError, KeyError, AttributeError, IndexError, RuntimeError):
        raise IntakeError("REPLAY_GRADE_INPUT_OR_OUTPUT_REJECTED") from None
