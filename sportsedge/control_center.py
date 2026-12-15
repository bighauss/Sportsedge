"""Inactive, offline control-plane core. Only pinned metadata and digests cross it.

This is not a pricing engine, authentication mechanism, release gate or remote
service. Workers must use existing governed private runners and verify inputs.
"""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import time

SPORTS = ("NFL", "CBB", "CFB", "MLB", "PGA")
MAX_LEASE_ATTEMPTS = 3
_HOLD_REASONS = frozenset({"NO_DATA", "NO_PRICE", "NO_MODEL", "NO_PROVENANCE",
                           "UNVALIDATED", "AUDIT_FAILED", "RUNNER_FAILED"})


def parse_run_command(command: str) -> tuple[str, ...]:
    """The two approved run aliases expand identically; never execute text."""
    words = command.upper().split()
    if words[:2] not in (["RUN", "IT"], ["SPORTSEDGE", "RUN"]):
        raise ValueError("unsupported command")
    if len(words) == 2 or (len(words) == 3 and words[2] == "ALL"):
        return SPORTS
    if len(words) == 3 and words[2] in SPORTS:
        return (words[2],)
    raise ValueError("unsupported sport or extra arguments")


def _digest(value: str, length: int = 64) -> str:
    if not isinstance(value, str) or not re.fullmatch(f"[0-9a-f]{{{length}}}", value):
        raise ValueError(f"expected {length}-character lowercase hexadecimal digest")
    return value


def _utc(value: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(
        r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|\+00:00)", value
    ):
        raise ValueError("cutoff must be explicit UTC timestamp")
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(
        timezone.utc
    ).isoformat(timespec="microseconds").replace("+00:00", "Z")


@dataclass(frozen=True)
class RunSpec:
    sport: str
    commit_sha: str
    model_sha256: str
    snapshot_sha256: str  # exact DK board/receipt digest
    inputs_sha256: str    # frozen remaining input/config manifest digest
    cutoff_utc: str

    def __post_init__(self):
        if self.sport not in SPORTS:
            raise ValueError("unsupported sport")
        _digest(self.commit_sha, 40)
        for value in (self.model_sha256, self.snapshot_sha256, self.inputs_sha256):
            _digest(value)
        object.__setattr__(self, "cutoff_utc", _utc(self.cutoff_utc))

    @property
    def run_id(self) -> str:
        payload = json.dumps({"schema": 1, **asdict(self)}, sort_keys=True,
                             separators=(",", ":"))
        return hashlib.sha256(payload.encode()).hexdigest()


@dataclass(frozen=True)
class Claim:
    run_id: str
    worker: str
    generation: int


class RunRegistry:
    """Local SQLite queue in an existing owner-only directory.

    All callers must share this same physical DB, not independent copies.
    Lease generations fence acceptance, not arbitrary worker side effects.
    Use only for inactive/synthetic execution until a governed adapter verifies
    private artifact bytes and input provenance before publication.
    """

    def __init__(self, root: Path):
        root = Path(root)
        info = root.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise ValueError("registry requires an existing owner-only directory")
        self.path = root / "control-center.sqlite3"
        try:
            fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            pass
        else:
            os.close(fd)
        info = self.path.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise ValueError("registry database must be an owner-only regular file")
        with self._transaction() as con:
            con.execute("""
                CREATE TABLE IF NOT EXISTS runs (
                    run_id TEXT PRIMARY KEY,
                    manifest TEXT NOT NULL,
                    state TEXT NOT NULL CHECK(state IN ('QUEUED','CLAIMED','DONE','QUARANTINED')),
                    worker TEXT,
                    generation INTEGER NOT NULL DEFAULT 0,
                    lease_until REAL,
                    artifact_sha256 TEXT,
                    reason TEXT
                )
            """)

            con.execute("""
                CREATE TABLE IF NOT EXISTS lease_retries (
                    run_id TEXT NOT NULL,
                    generation INTEGER NOT NULL,
                    retried_at REAL NOT NULL,
                    PRIMARY KEY (run_id, generation)
                )
            """)

    @contextmanager
    def _transaction(self):
        con = sqlite3.connect(self.path, timeout=10)
        con.row_factory = sqlite3.Row
        try:
            con.execute("BEGIN IMMEDIATE")
            yield con
            con.commit()
        except BaseException:
            con.rollback()
            raise
        finally:
            con.close()

    def submit(self, command: str, specs: list[RunSpec]) -> tuple[str, ...]:
        """Atomically enqueue all requested sports; missing/duplicate pins fail."""
        sports = parse_run_command(command)
        by_sport = {spec.sport: spec for spec in specs}
        if len(by_sport) != len(specs) or set(by_sport) != set(sports):
            raise ValueError("need exactly one complete pinned spec per requested sport")
        with self._transaction() as con:
            now = time.time()
            for sport in sports:
                spec = by_sport[sport]
                con.execute(
                    "INSERT INTO runs(run_id,manifest,state) VALUES (?,?,'QUEUED') "
                    "ON CONFLICT(run_id) DO NOTHING",
                    (spec.run_id, json.dumps(asdict(spec), sort_keys=True)),
                )
                self._quarantine_expired(con, now, spec.run_id)
        return tuple(by_sport[s].run_id for s in sports)

    @staticmethod
    def _quarantine_expired(con, now, target):
        # Stop after three claims since the last explicit operator retry.
        # Never reset generation: previous workers must remain fenced.
        con.execute(
            "UPDATE runs SET state='QUARANTINED',reason='LEASE_RETRY_LIMIT',lease_until=NULL "
            "WHERE state='CLAIMED' AND lease_until<=? AND (? IS NULL OR run_id=?) "
            "AND generation >= ? + COALESCE((SELECT MAX(generation) FROM lease_retries "
            "WHERE lease_retries.run_id=runs.run_id), 0)",
            (now, target, target, MAX_LEASE_ATTEMPTS),
        )

    def claim_next(self, worker: str, lease_seconds: int = 60, *, run_id: str | None = None) -> Claim | None:
        if not isinstance(worker, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", worker):
            raise ValueError("invalid local worker identifier")
        if type(lease_seconds) is not int or not 1 <= lease_seconds <= 3600:
            raise ValueError("lease must be 1–3600 seconds")
        with self._transaction() as con:
            now = time.time()
            target = _digest(run_id) if run_id is not None else None
            self._quarantine_expired(con, now, target)
            row = con.execute(
                "SELECT run_id,generation FROM runs WHERE (state='QUEUED' "
                "OR (state='CLAIMED' AND lease_until<=?)) AND (? IS NULL OR run_id=?) "
                "ORDER BY rowid LIMIT 1", (now, target, target),
            ).fetchone()
            if row is None:
                return None
            generation = row["generation"] + 1
            con.execute(
                "UPDATE runs SET state='CLAIMED',worker=?,generation=?,lease_until=? WHERE run_id=?",
                (worker, generation, now+lease_seconds, row["run_id"]),
            )
            return Claim(row["run_id"], worker, generation)

    def retry_expired(self, run_id: str, expected_generation: int) -> bool:
        """Owner-local retry of an exhausted offline lease, never a data hold."""
        _digest(run_id)
        if type(expected_generation) is not int or not 1 <= expected_generation < 2**63:
            raise ValueError("invalid expected generation")
        with self._transaction() as con:
            now = time.time()
            self._quarantine_expired(con, now, run_id)
            changed = con.execute(
                "UPDATE runs SET state='QUEUED',worker=NULL,reason=NULL "
                "WHERE run_id=? AND generation=? AND state='QUARANTINED' "
                "AND reason='LEASE_RETRY_LIMIT' AND lease_until IS NULL AND artifact_sha256 IS NULL",
                (run_id, expected_generation),
            )
            if changed.rowcount != 1:
                return False
            con.execute("INSERT INTO lease_retries(run_id,generation,retried_at) VALUES (?,?,?)",
                        (run_id, expected_generation, now))
            return True

    def renew(self, claim: Claim, lease_seconds: int) -> bool:
        """Extend only an active, matching claim; never resurrect expired work."""
        if type(lease_seconds) is not int or not 1 <= lease_seconds <= 3600:
            raise ValueError("lease must be 1–3600 seconds")
        with self._transaction() as con:
            now = time.time()
            changed = con.execute(
                "UPDATE runs SET lease_until=MAX(lease_until,?) WHERE run_id=? "
                "AND state='CLAIMED' AND worker=? AND generation=? AND lease_until>?",
                (now + lease_seconds, claim.run_id, claim.worker, claim.generation, now),
            )
            return changed.rowcount == 1

    def _terminal(self, claim: Claim, state: str, artifact: str | None, reason: str | None) -> bool:
        with self._transaction() as con:
            changed = con.execute(
                "UPDATE runs SET state=?,artifact_sha256=?,reason=?,lease_until=NULL "
                "WHERE run_id=? AND state='CLAIMED' AND worker=? AND generation=? "
                "AND lease_until>?",
                (state, artifact, reason, claim.run_id, claim.worker, claim.generation, time.time()),
            )
            return changed.rowcount == 1

    def complete(self, claim: Claim, artifact_sha256: str) -> bool:
        """Accept a digest once. Not evidence that an artifact is authentic."""
        return self._terminal(claim, "DONE", _digest(artifact_sha256), None)

    def quarantine(self, claim: Claim, reason: str) -> bool:
        if reason not in _HOLD_REASONS:
            raise ValueError("unknown quarantine reason")
        return self._terminal(claim, "QUARANTINED", None, reason)

    def get(self, run_id: str) -> dict | None:
        with self._transaction() as con:
            row = con.execute("SELECT * FROM runs WHERE run_id=?", (_digest(run_id),)).fetchone()
            return dict(row) if row else None

    def list_runs(self) -> list[dict]:
        with self._transaction() as con:
            return [dict(row) for row in con.execute("SELECT * FROM runs ORDER BY rowid")]
