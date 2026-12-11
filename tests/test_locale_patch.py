import tempfile
import unittest
from pathlib import Path

from tools.ze.locale_patch import LocalePatchError, find_locale_strings, patch_file, patch_locale

NEEDLE = "ja-JP".encode("utf-16le")


class LocalePatchTests(unittest.TestCase):
    def test_patch_single_occurrence(self):
        payload = b"prefix" + NEEDLE + b"\x00\x00" + b"suffix"
        patched, report = patch_locale(payload)
        self.assertEqual(report["offset"], 6)
        self.assertEqual(patched[6 : 6 + len(NEEDLE)], "zh-CN".encode("utf-16le"))
        self.assertEqual(len(patched), len(payload))
        diff = sum(1 for a, b in zip(payload, patched) if a != b)
        self.assertEqual(diff, 4)
        self.assertEqual(payload[6 : 6 + len(NEEDLE)], NEEDLE)

    def test_ambiguous_requires_offset(self):
        payload = NEEDLE + b"\x00\x00" + NEEDLE + b"\x00\x00"
        self.assertEqual(len(find_locale_strings(payload)), 2)
        with self.assertRaises(LocalePatchError):
            patch_locale(payload)
        patched, report = patch_locale(payload, offset=len(NEEDLE) + 2)
        self.assertEqual(report["offset"], len(NEEDLE) + 2)
        self.assertEqual(patched[: len(NEEDLE)], NEEDLE)

    def test_missing_terminator_is_rejected(self):
        with self.assertRaises(LocalePatchError):
            patch_locale(NEEDLE + b"XX")

    def test_bad_offset_is_rejected(self):
        payload = NEEDLE + b"\x00\x00"
        with self.assertRaises(LocalePatchError):
            patch_locale(payload, offset=1)

    def test_patch_file(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            source = root / "engine.dll"
            source.write_bytes(b"MZ" + NEEDLE + b"\x00\x00")
            output = root / "engine.patched.dll"
            report = patch_file(source, output)
            self.assertTrue(output.exists())
            self.assertEqual(report["before"], "ja-JP")
            self.assertEqual(report["after"], "zh-CN")
            self.assertEqual(output.stat().st_size, source.stat().st_size)


if __name__ == "__main__":
    unittest.main()
