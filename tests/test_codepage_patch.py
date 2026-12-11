import tempfile
import unittest
from pathlib import Path

from tools.ze.codepage_patch import CodepagePatchError, find_name, patch_file, patch_name

BEFORE = b"Japanese_Japan.932"


class CodepagePatchTests(unittest.TestCase):
    def test_patch_unique_name(self):
        payload = b"prefix" + BEFORE + b"\x00" + b"suffix"
        patched, report = patch_name(payload)
        self.assertEqual(report["offset"], 6)
        self.assertIn(b"Chinese_China.936\x00", patched)
        self.assertEqual(len(patched), len(payload))
        self.assertEqual(payload[6 : 6 + len(BEFORE)], BEFORE)

    def test_ambiguous_name_is_rejected(self):
        payload = BEFORE + b"\x00" + BEFORE + b"\x00"
        self.assertEqual(len(find_name(payload, BEFORE)), 2)
        with self.assertRaises(CodepagePatchError):
            patch_name(payload)

    def test_longer_name_is_rejected(self):
        with self.assertRaises(CodepagePatchError):
            patch_name(BEFORE + b"\x00", after=b"Chinese_China.93600")

    def test_patch_file(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            source = root / "engine.dll"
            source.write_bytes(b"MZ" + BEFORE + b"\x00" + b"end")
            output = root / "engine.patched.dll"
            report = patch_file(source, output)
            self.assertTrue(output.exists())
            self.assertEqual(report["after"], "Chinese_China.936")
            self.assertEqual(output.stat().st_size, source.stat().st_size)


if __name__ == "__main__":
    unittest.main()
