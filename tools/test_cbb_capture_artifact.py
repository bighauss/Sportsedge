import hashlib
import io
import stat
import zipfile
from dataclasses import replace

import pytest

from tools.cbb_capture_artifact import CapturePin, TrustedObservation, verify_capture_artifact


def make_zip(entries=None):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, data in entries or [("cbb-source.cms", b"synthetic ciphertext")]:
            zf.writestr(name, data)
    return buf.getvalue()


def evidence(raw=None):
    raw = make_zip() if raw is None else raw
    pin = CapturePin(123, 456, 789, 10, 2, 11, "a" * 40)
    obs = TrustedObservation(
        repository_id=123, head_repository_id=123, owner_id=456, actor_id=456,
        triggering_actor_id=456, workflow_id=789, run_id=10, attempt=2,
        head_sha="a" * 40, head_branch="main", event="workflow_dispatch",
        run_succeeded=True, capture_upload_succeeded=True, artifact_id=11,
        artifact_name="cbb-source-sealed-10-2", artifact_expired=False,
        archive_size=len(raw), archive_digest="sha256:" + hashlib.sha256(raw).hexdigest(),
    )
    return pin, obs, raw


def test_returns_exact_ciphertext_and_both_hashes():
    pin, obs, raw = evidence()
    proof = verify_capture_artifact(pin, obs, raw)
    assert proof.ciphertext == b"synthetic ciphertext"
    assert proof.ciphertext_sha256 == hashlib.sha256(proof.ciphertext).hexdigest()
    assert proof.archive_sha256 == obs.archive_digest[7:]
    assert (proof.run_id, proof.attempt, proof.artifact_id) == (10, 2, 11)


@pytest.mark.parametrize(("field", "value"), [
    ("repository_id", 999), ("head_repository_id", 999), ("owner_id", 999),
    ("actor_id", 999), ("triggering_actor_id", 999), ("workflow_id", 999),
    ("run_id", 999), ("attempt", 1), ("artifact_id", 12),
    ("head_sha", "b" * 40), ("head_branch", "other"), ("event", "pull_request"),
    ("run_succeeded", False), ("capture_upload_succeeded", False),
    ("artifact_name", "cbb-source-sealed-10-1"), ("artifact_expired", True),
    ("archive_size", 1), ("archive_digest", "sha256:" + "a" * 64),
])
def test_bad_metadata_is_held(field, value):
    pin, obs, raw = evidence()
    with pytest.raises(ValueError, match="^CBB_ARTIFACT_"):
        verify_capture_artifact(pin, replace(obs, **{field: value}), raw)


def test_modified_archive_and_non_zip_are_held():
    pin, obs, raw = evidence()
    with pytest.raises(ValueError, match="ARCHIVE_DIGEST"):
        verify_capture_artifact(pin, obs, raw[:-1] + b"x")
    with pytest.raises(ValueError, match="ARCHIVE_FORMAT"):
        verify_capture_artifact(*evidence(b"not-a-zip"))


@pytest.mark.parametrize("entries", [
    [("../cbb-source.cms", b"x")],
    [("cbb-source.cms", b"")],
    [("cbb-source.cms", b"x"), ("other", b"y")],
])
def test_unexpected_members_are_held(entries):
    with pytest.raises(ValueError, match="MEMBER"):
        verify_capture_artifact(*evidence(make_zip(entries)))


def test_symbolic_link_member_is_held():
    zi = zipfile.ZipInfo("cbb-source.cms")
    zi.create_system = 3
    zi.external_attr = (stat.S_IFLNK | 0o700) << 16
    with pytest.raises(ValueError, match="MEMBER"):
        verify_capture_artifact(*evidence(make_zip([(zi, b"elsewhere")])))


def test_caller_cannot_use_bool_as_numeric_attempt():
    pin, obs, raw = evidence()
    with pytest.raises(ValueError, match="PROVENANCE"):
        verify_capture_artifact(replace(pin, attempt=1), replace(obs, attempt=True), raw)


def test_size_cap_precedes_zip_parse(monkeypatch):
    pin, obs, raw = evidence()
    monkeypatch.setattr("tools.cbb_capture_artifact._MAX_BYTES", len(raw) - 1)
    with pytest.raises(ValueError, match="ARCHIVE_SIZE"):
        verify_capture_artifact(pin, obs, raw)


def test_member_size_cap_even_when_compressed_archive_fits(monkeypatch):
    pin, obs, raw = evidence(make_zip([("cbb-source.cms", b"x" * 4096)]))
    assert len(raw) < 256
    monkeypatch.setattr("tools.cbb_capture_artifact._MAX_BYTES", 256)
    with pytest.raises(ValueError, match="MEMBER_FORMAT"):
        verify_capture_artifact(pin, obs, raw)
