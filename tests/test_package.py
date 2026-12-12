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

    def test_build_vlr_package_uses_jp_archive(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            source = root / "source.bin"
            target = root / "target.bin"
            source.write_bytes(b"A" * 4096)
            target.write_bytes(b"A" * 4096 + b"B" * 64)
            patch = root / "patch.bin"
            make_patch(source, target, patch)
            plan = root / "plan.json"
            plan.write_text(
                json.dumps(
                    {
                        "stats": {
                            "changed": 4,
                            "in_place": 2,
                            "append": 2,
                            "zip-replaced": 1,
                            "zip-kept": 2,
                            "skip-uncertain": 1,
                        },
                        "kinds": {"lua": 1, "font": 1, "zip": 1, "dds": 1},
                    }
                ),
                encoding="utf-8",
            )
            output = root / "vlr.zip"
            build_package(patch, output, plan=plan, profile="vlr")
            with zipfile.ZipFile(output) as archive:
                names = set(archive.namelist())
                self.assertEqual(
                    names,
                    {"apply.ps1", "launch-ja.ps1", "README.md", "patch.bin", "manifest.json"},
                )
                manifest = json.loads(archive.read("manifest.json"))
            self.assertEqual(manifest["source"]["file"], "ze2_data_jp.bin")
            self.assertEqual(manifest["resources"]["lua"], 1)
            self.assertEqual(manifest["resources"]["zip_replaced"], 1)
            self.assertIn("VLR 汉化补丁", manifest["translation_source"])


if __name__ == "__main__":
    unittest.main()
