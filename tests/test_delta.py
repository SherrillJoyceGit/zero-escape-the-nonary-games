import tempfile
import unittest
from pathlib import Path

from tools.ze.delta import DeltaError, apply_patch, make_patch, read_header
from tools.ze.archive import sha256_file


class DeltaTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.source = self.root / "source.bin"
        self.source.write_bytes(bytes(range(256)) * 40)
        target = bytearray(self.source.read_bytes())
        target[100:120] = b"\xAA" * 20
        target[5000:5200] = b"\xBB" * 200
        target += b"TAIL-DATA" * 100
        self.target = self.root / "target.bin"
        self.target.write_bytes(bytes(target))

    def tearDown(self):
        self.temp.cleanup()

    def test_roundtrip(self):
        patch = self.root / "patch.bin"
        report = make_patch(self.source, self.target, patch)
        self.assertEqual(report["source_sha256"], sha256_file(self.source))
        self.assertEqual(report["target_sha256"], sha256_file(self.target))
        header = read_header(patch)
        self.assertEqual(header["target_size"], self.target.stat().st_size)
        copy = self.root / "copy.bin"
        copy.write_bytes(self.source.read_bytes())
        result = apply_patch(copy, patch)
        self.assertEqual(result["sha256"], sha256_file(self.target))
        self.assertEqual(copy.read_bytes(), self.target.read_bytes())

    def test_wrong_source_is_rejected(self):
        patch = self.root / "patch.bin"
        make_patch(self.source, self.target, patch)
        other = self.root / "other.bin"
        other.write_bytes(b"x" * 100)
        with self.assertRaises(DeltaError):
            apply_patch(other, patch)

    def test_target_smaller_is_rejected(self):
        smaller = self.root / "smaller.bin"
        smaller.write_bytes(b"x")
        with self.assertRaises(DeltaError):
            make_patch(self.source, smaller, self.root / "bad.patch")


if __name__ == "__main__":
    unittest.main()
