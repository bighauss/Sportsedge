"""Synthetic archive admission; no real board or card bytes."""
import hashlib
import io
import stat
import unittest
import zipfile
import warnings
from unittest.mock import patch

from sportsedge.validation.private_replay_archive import (
    ArchiveHold, repack_archive, verify_archive,
)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def archive(entries):
    dest = io.BytesIO()
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in entries:
            z.writestr(name, data)
    return dest.getvalue()


class PrivateReplayArchiveTests(unittest.TestCase):
    def setUp(self):
        self.original = archive([
            ("../source.pdf", b"synthetic capture"),
            ("outputs/receipt.json", b'{"paper":true}'),
        ])

    def test_explicit_alias_preserves_every_byte_and_original(self):
        before = sha(self.original)
        new = repack_archive(self.original, before,
                             {"../source.pdf": "inputs/source.pdf"})
        self.assertEqual(sha(self.original), before)
        result = verify_archive(new, sha(new))
        self.assertEqual(result["source_sha256"], before)
        self.assertEqual(result["members"], 2)
        with zipfile.ZipFile(io.BytesIO(new)) as z:
            self.assertEqual(z.read("inputs/source.pdf"), b"synthetic capture")
            self.assertEqual(z.read("outputs/receipt.json"), b'{"paper":true}')
        self.assertEqual(new, repack_archive(
            self.original, before, {"../source.pdf": "inputs/source.pdf"}))

    def test_no_implicit_repair_or_dropped_member(self):
        for aliases in ({}, {"../source.pdf": "../still.pdf"},
                        {"../source.pdf": "inputs/source.pdf", "missing": "x"}):
            with self.subTest(aliases=aliases), self.assertRaises(ArchiveHold):
                repack_archive(self.original, sha(self.original), aliases)

    def test_wrong_source_or_envelope_digest(self):
        with self.assertRaises(ArchiveHold):
            repack_archive(self.original, "0" * 64, {})
        new = repack_archive(self.original, sha(self.original),
                             {"../source.pdf": "inputs/source.pdf"})
        with self.assertRaises(ArchiveHold):
            verify_archive(new, "0" * 64)

    def test_alias_collisions_and_unsafe_names(self):
        for target in ("outputs/receipt.json", "OUTPUTS", "manifest.json",
                       "x/../../escape", "/absolute", "C:/absolute",
                       "a\\b", "a/.", "NUL.txt", "x."):
            with self.subTest(target=target), self.assertRaises(ArchiveHold):
                repack_archive(self.original, sha(self.original),
                               {"../source.pdf": target})

    def test_symlink_and_ambiguous_member_refused(self):
        link = zipfile.ZipInfo("symlink")
        link.create_system = 3
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        data = archive([(link, b"../outside")])
        with self.assertRaises(ArchiveHold):
            repack_archive(data, sha(data), {})
        data = archive([("X/a", b"a"), ("x/A", b"b")])
        with self.assertRaises(ArchiveHold):
            repack_archive(data, sha(data), {})

    def test_tampered_manifest_or_member_never_verifies(self):
        new = repack_archive(self.original, sha(self.original),
                             {"../source.pdf": "inputs/source.pdf"})
        with zipfile.ZipFile(io.BytesIO(new)) as z:
            entries = [(name, z.read(name)) for name in z.namelist()]
        for altered in (
            [(name, b"modified" if name == "inputs/source.pdf" else value)
             for name, value in entries],
            [(name, value) for name, value in entries
             if name != "inputs/source.pdf"],
            entries + [("unlisted.csv", b"x")],
            [(name, b'{}' if name == "MANIFEST.json" else value)
             for name, value in entries],
        ):
            with self.subTest(count=len(altered)), self.assertRaises(ArchiveHold):
                value = archive(altered)
                verify_archive(value, sha(value))

    def test_directory_entries_are_transport_metadata_not_payloads(self):
        folder = zipfile.ZipInfo("inputs/")
        folder.create_system = 3
        folder.external_attr = (stat.S_IFDIR | 0o755) << 16
        original = archive([(folder, b""), ("../old/", b""),
                            ("inputs/a.pdf", b"capture"), ("../source.pdf", b"source")])
        new = repack_archive(original, sha(original), {"../source.pdf": "inputs/source.pdf"})
        self.assertEqual(verify_archive(new, sha(new))["members"], 2)
        with zipfile.ZipFile(io.BytesIO(new)) as z:
            self.assertEqual(set(z.namelist()), {
                "inputs/a.pdf", "inputs/source.pdf", "MANIFEST.json"})
        for bad in (archive([(folder, b"hidden payload"), ("file", b"x")]),
                    archive([("empty/", b"")])):
            with self.assertRaises(ArchiveHold):
                repack_archive(bad, sha(bad), {})

    def test_independent_repack_can_detect_a_self_consistent_omission(self):
        from sportsedge.validation.private_replay_archive import verify_repack
        import json
        original = archive([("first", b"capture"), ("second", b"receipt")])
        good = repack_archive(original, sha(original), {})
        self.assertEqual(verify_repack(original, sha(original), good, sha(good))["members"], 2)
        with zipfile.ZipFile(io.BytesIO(good)) as z:
            manifest = json.loads(z.read("MANIFEST.json"))
            manifest["members"] = [e for e in manifest["members"] if e["path"] != "second"]
            forged = archive([("first", z.read("first")), ("MANIFEST.json",
                json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode("ascii"))])
        self.assertEqual(verify_archive(forged, sha(forged))["members"], 1)
        with self.assertRaises(ArchiveHold):
            verify_repack(original, sha(original), forged, sha(forged))

    def test_canonical_transport_refuses_extra_dir_and_symlink_dir(self):
        original = archive([("file", b"x")])
        good = repack_archive(original, sha(original), {})
        with zipfile.ZipFile(io.BytesIO(good)) as z:
            extra = archive([(n, z.read(n)) for n in z.namelist()] + [("empty/", b"")])
        with self.assertRaises(ArchiveHold):
            verify_archive(extra, sha(extra))
        link = zipfile.ZipInfo("link/")
        link.create_system = 3
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        bad = archive([(link, b""), ("file", b"x")])
        with self.assertRaises(ArchiveHold):
            repack_archive(bad, sha(bad), {})

    def test_duplicate_original_and_case_variant_directories_refused(self):
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)
            dup = archive([("board", b"first"), ("board", b"second")])
        with self.assertRaises(ArchiveHold):
            repack_archive(dup, sha(dup), {})
        for entries in ([("Inputs/a", b"a"), ("inputs/b", b"b")],
                        [("x", b"a"), ("x/y", b"b")]):
            raw = archive(entries)
            with self.assertRaises(ArchiveHold):
                repack_archive(raw, sha(raw), {})

    def test_bounded_expansion_and_original_manifest_preserved(self):
        raw = archive([("MANIFEST.json", b"legacy metadata")])
        new = repack_archive(raw, sha(raw), {"MANIFEST.json": "original/MANIFEST.json"})
        with zipfile.ZipFile(io.BytesIO(new)) as z:
            self.assertEqual(z.read("original/MANIFEST.json"), b"legacy metadata")
        with patch("sportsedge.validation.private_replay_archive.MAX_EXPANDED", 2):
            with self.assertRaisesRegex(ArchiveHold, "EXPANDED_SIZE"):
                repack_archive(raw, sha(raw), {"MANIFEST.json": "original/MANIFEST.json"})

    def test_no_manifest_no_admission(self):
        raw = archive([("board.csv", b"dummy")])
        with self.assertRaises(ArchiveHold):
            verify_archive(raw, sha(raw))


if __name__ == "__main__":
    unittest.main()
