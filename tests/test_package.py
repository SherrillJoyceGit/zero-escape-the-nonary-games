import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from tools.ze.delta import make_patch, sha256_file
from tools.ze.package import build_package


class PackageTests(unittest.TestCase):
    def test_build_package_contains_runtime_files(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            source = root / "source.bin"
            target = root / "target.bin"
            source.write_bytes(b"A" * 4096)
            target.write_bytes(b"A" * 4000 + b"B" * 96)
            patch = root / "patch.bin"
            make_patch(source, target, patch)
            output = root / "package.zip"
            report = build_package(patch, output)
            self.assertTrue(output.exists())
            with zipfile.ZipFile(output) as archive:
                names = set(archive.namelist())
                self.assertEqual(
                    names,
                    {"apply.ps1", "launch-jp.ps1", "PACKAGE_README.md", "patch.bin", "manifest.json"},
                )
                manifest = json.loads(archive.read("manifest.json"))
            self.assertEqual(manifest["source"]["sha256"], sha256_file(source))
            self.assertEqual(manifest["target"]["sha256"], sha256_file(target))
            self.assertEqual(manifest["patch"]["sha256"], sha256_file(patch))


if __name__ == "__main__":
    unittest.main()
