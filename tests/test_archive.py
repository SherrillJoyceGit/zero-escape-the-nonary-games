import hashlib
import tempfile
import unittest
from pathlib import Path

from tools.ze.archive import Archive, ArchiveError, sha256_file
from tests.synthetic import build_archive

SIR1 = b"SIR1" + b"\x00" * 4 + b"Abad_010_010_02_00\x00Talk\x00\x8e\x9a\x00abc\x00"


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.source = build_archive(
            self.root / "sample.bin",
            [(10, SIR1, 0x0A0B0C0D), (20, bytes(range(256)) * 2, 0x11223344), (30, b"", 0x55667788)],
        )

    def tearDown(self):
        self.temp.cleanup()

    def test_summary_and_entries(self):
        archive = Archive(self.source)
        self.assertEqual(archive.count, 3)
        self.assertEqual(archive.entry(10).stored_size, len(SIR1))
        self.assertEqual(archive.resource(10), SIR1)
        self.assertTrue(archive.summary()["sha256"])

    def test_roundtrip_is_byte_identical(self):
        archive = Archive(self.source)
        output = self.root / "roundtrip.bin"
        report = archive.roundtrip(output)
        self.assertTrue(report["byte_identical"])
        self.assertEqual(sha256_file(self.source), sha256_file(output))

    def test_replace_in_place(self):
        archive = Archive(self.source)
        original = archive.resource(20)
        updated = bytes([original[0] ^ 0xFF]) + original[1:]
        output = self.root / "inplace.bin"
        archive.rewrite(output, {20: updated})
        self.assertEqual(output.stat().st_size, self.source.stat().st_size)
        written = Archive(output)
        self.assertEqual(written.resource(20), updated)
        self.assertEqual(written.resource(10), SIR1)
        archive.verify_rewrite(output, {20: updated}, full=True)

    def test_append_grows_archive_and_updates_index(self):
        archive = Archive(self.source)
        larger = archive.resource(20) + b"tail"
        output = self.root / "append.bin"
        archive.rewrite(output, {20: larger})
        written = Archive(output)
        self.assertEqual(written.resource(20), larger)
        self.assertEqual(written.entry(20).offset % 16, 0)
        self.assertEqual(written.entry(20).stored_size, len(larger))
        self.assertEqual(written.resource(10), SIR1)
        archive.verify_rewrite(output, {20: larger}, full=True)

    def test_shrinking_uses_append(self):
        archive = Archive(self.source)
        smaller = archive.resource(20)[:64]
        output = self.root / "shrink.bin"
        archive.rewrite(output, {20: smaller})
        written = Archive(output)
        self.assertEqual(written.resource(20), smaller)
        self.assertEqual(written.entry(20).stored_size, len(smaller))
        self.assertEqual(written.resource(10), SIR1)

    def test_existing_output_is_rejected(self):
        archive = Archive(self.source)
        output = self.root / "exists.bin"
        output.write_bytes(b"x")
        with self.assertRaises(ArchiveError):
            archive.rewrite(output, {20: bytes(range(256)) * 2})

    def test_missing_entry_is_rejected(self):
        archive = Archive(self.source)
        with self.assertRaises(ArchiveError):
            archive.rewrite(self.root / "missing.bin", {999: b"x"})

    def test_tampered_file_is_rejected(self):
        data = bytearray(self.source.read_bytes())
        data[0] ^= 0xFF
        tampered = self.root / "tampered.bin"
        tampered.write_bytes(data)
        with self.assertRaises(ArchiveError):
            Archive(tampered)


if __name__ == "__main__":
    unittest.main()
