"""Byte-preserving local transport for private frozen replay evidence.

No extraction, provider IO, model execution or source authentication. A digest
must come from the separately retained receipt, not a claim inside the ZIP.
"""
from __future__ import annotations

import hashlib
import io
import json
import re
import stat
import zipfile
import zlib

MANIFEST = "MANIFEST.json"
MAX_ARCHIVE = 64 * 1024 * 1024
MAX_EXPANDED = 128 * 1024 * 1024
MAX_FILES = 500


class ArchiveHold(ValueError):
    """Transport is not safe for replay admission (no price data in errors)."""


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _check_digest(data, expected):
    if not isinstance(data, bytes) or len(data) > MAX_ARCHIVE:
        raise ArchiveHold("ARCHIVE_SIZE_OR_TYPE")
    if not isinstance(expected, str) or _sha(data) != expected:
        raise ArchiveHold("ARCHIVE_DIGEST_MISMATCH")


def _name(name):
    if not isinstance(name, str) or len(name) > 512:
        raise ArchiveHold("UNSAFE_MEMBER_PATH")
    for part in name.split("/"):
        if (not re.fullmatch(r"[A-Za-z0-9_. -]+", part) or part in (".", "..")
                or part.endswith((".", " "))
                or re.fullmatch(r"(?i:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])",
                                part.split(".")[0])):
            raise ArchiveHold("UNSAFE_MEMBER_PATH")
    return name


def _names(names):
    seen = set()
    directories = {}
    for name in names:
        name = _name(name)
        parts = name.split("/")
        folded = name.casefold()
        if folded in seen or folded in directories:
            raise ArchiveHold("AMBIGUOUS_MEMBER_PATH")
        for i in range(1, len(parts)):
            parent = "/".join(parts[:i])
            key = parent.casefold()
            if key in seen or directories.get(key, parent) != parent:
                raise ArchiveHold("AMBIGUOUS_MEMBER_PATH")
            directories[key] = parent
        seen.add(folded)


def _members(data, *, legacy_directories=False):
    """Read bounded regular-file members in place. Never call extract."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            infos = z.infolist()
            if not infos or len(infos) > MAX_FILES:
                raise ArchiveHold("MEMBER_COUNT")
            if sum(i.file_size for i in infos) > MAX_EXPANDED:
                raise ArchiveHold("EXPANDED_SIZE")
            result = {}
            seen = set()
            for i in infos:
                mode = stat.S_IFMT(i.external_attr >> 16)
                if (i.filename != i.orig_filename or i.filename in seen
                        or i.flag_bits & 1 or i.compress_type not in
                        (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)):
                    raise ArchiveHold("UNSAFE_OR_DUPLICATE_MEMBER")
                seen.add(i.filename)
                if i.is_dir():
                    # A legacy directory entry carries no file payload. Its
                    # original metadata remains in the separately retained ZIP.
                    if (not legacy_directories or mode not in (0, stat.S_IFDIR)
                            or i.file_size != 0 or z.read(i) != b""):
                        raise ArchiveHold("UNSAFE_DIRECTORY_MEMBER")
                    continue
                if mode not in (0, stat.S_IFREG):
                    raise ArchiveHold("UNSAFE_OR_DUPLICATE_MEMBER")
                content = z.read(i)
                if len(content) != i.file_size:
                    raise ArchiveHold("MEMBER_SIZE")
                result[i.filename] = content
            if not result:
                raise ArchiveHold("NO_FILE_PAYLOADS")
            return result
    except (OSError, RuntimeError, ValueError, EOFError,
            zipfile.BadZipFile, NotImplementedError, zlib.error) as exc:
        if isinstance(exc, ArchiveHold):
            raise
        raise ArchiveHold("UNREADABLE_ARCHIVE") from None


def _json(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=True).encode("ascii")


def _entry(source, target, content):
    return {"source_member": source, "path": target, "bytes": len(content),
            "sha256": _sha(content)}


def repack_archive(original: bytes, expected_sha256: str,
                   aliases: dict[str, str]) -> bytes:
    """Create a NEW envelope, using explicit aliases for unsafe legacy names.

    Every file payload is retained; empty directory entries are metadata only.
    No file may be dropped, overwritten, or implicitly renamed. Return bytes
    to the authorized caller for private storage; retain the original separately.
    """
    _check_digest(original, expected_sha256)
    members = _members(original, legacy_directories=True)
    if not isinstance(aliases, dict) or not aliases.keys() <= members.keys():
        raise ArchiveHold("UNKNOWN_ALIAS")
    targets = {source: aliases.get(source, source) for source in members}
    _names([MANIFEST, *targets.values()])
    entries = sorted(
        (_entry(source, target, members[source]) for source, target in targets.items()),
        key=lambda item: item["path"],
    )
    manifest = {"version": 1, "source_sha256": expected_sha256, "members": entries}
    buffer = io.BytesIO()
    # ZIP timestamps are transport metadata, explicitly not capture clocks.
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as z:
        for entry in entries:
            z.writestr(zipfile.ZipInfo(entry["path"]),
                       members[entry["source_member"]], zipfile.ZIP_DEFLATED)
        z.writestr(zipfile.ZipInfo(MANIFEST), _json(manifest), zipfile.ZIP_DEFLATED)
    result = buffer.getvalue()
    summary, retained = _verify_envelope(result, _sha(result))
    _match_source(members, expected_sha256, summary, retained)
    return result


def _verify_envelope(envelope, expected_sha256):
    _check_digest(envelope, expected_sha256)
    members = _members(envelope)
    _names(members)
    body = members.pop(MANIFEST, None)
    if body is None:
        raise ArchiveHold("MISSING_MANIFEST")
    try:
        manifest = json.loads(body)
        if (not isinstance(manifest, dict) or set(manifest) !=
                {"version", "source_sha256", "members"}
                or type(manifest["version"]) is not int or manifest["version"] != 1
                or not isinstance(manifest["source_sha256"], str)
                or not re.fullmatch(r"[0-9a-f]{64}", manifest["source_sha256"])
                or not isinstance(manifest["members"], list) or not members):
            raise ArchiveHold("INVALID_MANIFEST")
        entries = manifest["members"]
        sources = {}
        paths = set()
        for entry in entries:
            if not isinstance(entry, dict) or set(entry) != {
                "source_member", "path", "bytes", "sha256"
            }:
                raise ArchiveHold("INVALID_MANIFEST")
            source, path = entry["source_member"], entry["path"]
            if (not isinstance(source, str) or not source or "\x00" in source
                    or not isinstance(path, str) or path not in members
                    or source in sources or path in paths
                    or type(entry["bytes"]) is not int
                    or entry != _entry(source, path, members[path])):
                raise ArchiveHold("MEMBER_EVIDENCE_MISMATCH")
            sources[source] = members[path]
            paths.add(path)
        if paths != set(members) or _json(manifest) != body:
            raise ArchiveHold("MEMBER_CENSUS_OR_MANIFEST_MISMATCH")
    except (TypeError, ValueError, UnicodeError, RecursionError):
        raise ArchiveHold("INVALID_OR_MISMATCHED_MANIFEST") from None
    return {"status": "BYTE_VERIFIED_SOURCE_UNATTESTED",
            "source_sha256": manifest["source_sha256"],
            "envelope_sha256": expected_sha256, "members": len(members),
            "bytes": sum(len(content) for content in members.values())}, sources


def verify_archive(envelope: bytes, expected_sha256: str) -> dict:
    """Check exact envelope hash and its declared file census.

    Aggregate metadata only. This checks internal consistency, not whether all
    original files were retained. Use verify_repack with both retained ZIPs
    for that claim; neither function authenticates the underlying sources.
    """
    summary, _ = _verify_envelope(envelope, expected_sha256)
    return summary


def _match_source(members, original_sha256, summary, retained):
    if summary["source_sha256"] != original_sha256 or members != retained:
        raise ArchiveHold("ORIGINAL_FILE_CENSUS_OR_BYTES_MISMATCH")


def verify_repack(original: bytes, original_sha256: str,
                  envelope: bytes, envelope_sha256: str) -> dict:
    """Independently compare every original file by name and exact bytes.

    Both expected digests must be separately retained receipts. Directory
    metadata remains in the unchanged source ZIP and is never extracted.
    Still no source attestation, sport-specific acceptance, card or grading.
    """
    _check_digest(original, original_sha256)
    members = _members(original, legacy_directories=True)
    summary, retained = _verify_envelope(envelope, envelope_sha256)
    _match_source(members, original_sha256, summary, retained)
    return {**summary, "original_file_bytes_match": True}
