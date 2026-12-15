"""Offline guard for a pinned, encrypted CBB Actions artifact.

Not a metadata fetcher or authentication mechanism. Only a trusted owner adapter
may construct TrustedObservation after checking the authenticated exact attempt,
sole capture/upload job and artifact's run, repository, SHA and upload window.
Never turn caller-supplied JSON or stdout into a TrustedObservation. This module
does not decrypt or change pricing eligibility and has no CLI.
"""

import hashlib
import io
import re
import stat
import zipfile
import zlib
from dataclasses import dataclass, field

_MAX_BYTES = 64 * 1024 * 1024


@dataclass(frozen=True)
class CapturePin:
    repository_id: int
    owner_id: int
    workflow_id: int
    run_id: int
    attempt: int
    artifact_id: int
    head_sha: str


@dataclass(frozen=True)
class TrustedObservation:
    repository_id: int
    head_repository_id: int
    owner_id: int
    actor_id: int
    triggering_actor_id: int
    workflow_id: int
    run_id: int
    attempt: int
    head_sha: str
    head_branch: str
    event: str
    run_succeeded: bool
    capture_upload_succeeded: bool
    artifact_id: int
    artifact_name: str
    artifact_expired: bool
    archive_size: int
    archive_digest: str


@dataclass(frozen=True)
class VerifiedCapture:
    run_id: int
    attempt: int
    artifact_id: int
    archive_sha256: str
    ciphertext_sha256: str
    ciphertext: bytes = field(repr=False)


def _positive_int(value):
    return type(value) is int and value > 0


def verify_capture_artifact(pin: CapturePin, observed: TrustedObservation, archive: bytes) -> VerifiedCapture:
    """Check metadata against independent pins, then verify ZIP and return the sole CMS member."""
    ids = (
        (pin.repository_id, observed.repository_id),
        (pin.repository_id, observed.head_repository_id),
        (pin.owner_id, observed.owner_id),
        (pin.owner_id, observed.actor_id),
        (pin.owner_id, observed.triggering_actor_id),
        (pin.workflow_id, observed.workflow_id),
        (pin.run_id, observed.run_id),
        (pin.attempt, observed.attempt),
        (pin.artifact_id, observed.artifact_id),
    )
    if (
        any(not (_positive_int(a) and _positive_int(b) and a == b) for a, b in ids)
        or not isinstance(pin.head_sha, str)
        or not re.fullmatch(r"[0-9a-f]{40}", pin.head_sha)
        or observed.head_sha != pin.head_sha
        or observed.head_branch != "main"
        or observed.event != "workflow_dispatch"
        or observed.run_succeeded is not True
        or observed.capture_upload_succeeded is not True
        or observed.artifact_expired is not False
        or observed.artifact_name != f"cbb-source-sealed-{pin.run_id}-{pin.attempt}"
    ):
        raise ValueError("CBB_ARTIFACT_PROVENANCE")
    if (
        not isinstance(archive, bytes)
        or not _positive_int(observed.archive_size)
        or observed.archive_size != len(archive)
        or len(archive) > _MAX_BYTES
    ):
        raise ValueError("CBB_ARTIFACT_ARCHIVE_SIZE")
    digest = hashlib.sha256(archive).hexdigest()
    if observed.archive_digest != f"sha256:{digest}":
        raise ValueError("CBB_ARTIFACT_ARCHIVE_DIGEST")
    try:
        with zipfile.ZipFile(io.BytesIO(archive)) as bundle:
            members = bundle.infolist()
            if len(members) != 1:
                raise ValueError("CBB_ARTIFACT_MEMBER_COUNT")
            member = members[0]
            file_type = stat.S_IFMT(member.external_attr >> 16)
            if (
                member.orig_filename != "cbb-source.cms"
                or member.filename != "cbb-source.cms"
                or member.is_dir() or member.external_attr & 0x10
                or file_type not in (0, stat.S_IFREG)
                or member.flag_bits & 1
                or member.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                or not 0 < member.file_size <= _MAX_BYTES
            ):
                raise ValueError("CBB_ARTIFACT_MEMBER_FORMAT")
            with bundle.open(member) as source:
                ciphertext = source.read(_MAX_BYTES + 1)
            if len(ciphertext) != member.file_size:
                raise ValueError("CBB_ARTIFACT_MEMBER_SIZE")
    except (zipfile.BadZipFile, zlib.error, EOFError, RuntimeError, NotImplementedError):
        raise ValueError("CBB_ARTIFACT_ARCHIVE_FORMAT") from None
    return VerifiedCapture(
        pin.run_id, pin.attempt, pin.artifact_id, digest,
        hashlib.sha256(ciphertext).hexdigest(), ciphertext,
    )
