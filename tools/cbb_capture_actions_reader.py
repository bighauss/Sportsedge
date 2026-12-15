"""Compose the private CBB capture checks with an authorized GitHub read transport.

This is not a transport, CLI, key store, decryptor, or live pricing admission.
The owner process supplies a service-authenticated reader for GET-only paths
under api.github.com. It must cap JSON/timeouts, handle only known HTTPS archive
redirects without forwarding GitHub credentials, and never log redirect URLs.
"""

from tools.cbb_capture_action_metadata import normalize_capture_observation
from tools.cbb_capture_artifact import (
    CapturePin, VerifiedCapture, _MAX_BYTES, _positive_int, verify_capture_artifact,
)

_ROOT = "/repos/bighauss/Sportsedge/actions"


def read_verified_capture(pin: CapturePin, *, get_json, open_archive) -> VerifiedCapture:
    """Read exact attempt and artifact by pin; do not fetch bytes on metadata failure."""
    if not all(_positive_int(n) for n in (pin.run_id, pin.attempt, pin.artifact_id)):
        raise ValueError("CBB_ACTION_METADATA")
    exact = f"{_ROOT}/runs/{pin.run_id}/attempts/{pin.attempt}"
    name = f"cbb-source-sealed-{pin.run_id}-{pin.attempt}"
    # Two records are enough to prove ambiguity; count and length must both be one.
    try:
        run = get_json(exact)
        jobs = get_json(exact + "/jobs?per_page=2")
        artifacts = get_json(f"{_ROOT}/runs/{pin.run_id}/artifacts?name={name}&per_page=2")
    except Exception:
        raise ValueError("CBB_ACTION_METADATA_READ") from None
    observed = normalize_capture_observation(pin, run, jobs, artifacts)
    size = observed.archive_size
    if not 0 < size <= _MAX_BYTES:
        raise ValueError("CBB_ARTIFACT_ARCHIVE_SIZE")
    archive = bytearray()
    malformed_length = False
    try:
        with open_archive(f"{_ROOT}/artifacts/{pin.artifact_id}/zip") as source:
            while len(archive) <= size:
                limit = min(64 * 1024, size + 1 - len(archive))
                block = source.read(limit)
                if not isinstance(block, bytes) or len(block) > limit:
                    malformed_length = True
                    break
                if not block:
                    break
                archive.extend(block)
    except Exception:
        raise ValueError("CBB_ACTION_ARCHIVE_READ") from None
    if malformed_length or len(archive) != size:
        raise ValueError("CBB_ARTIFACT_ARCHIVE_SIZE")
    return verify_capture_artifact(pin, observed, bytes(archive))
