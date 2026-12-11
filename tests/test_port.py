import json
import tempfile
import unittest
from pathlib import Path

from tools.ze.archive import Archive, sha256_file
from tools.ze.port import build, plan_and_collect
from tools.ze.steam_patch import BlockSet
from tests.synthetic import build_archive, split_blocks

OLD_100 = b"SIR1" + b"\x00\x00\x00\x00" + b"A" * 60
NEW_300 = b"B" * 350
NEW_400 = b"NEWRES"


class PortTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.old = build_archive(
            self.root / "old.bin",
            [(100, OLD_100, 0x0A1), (200, (bytes(range(256)) * 2)[:300], 0x0A2), (300, b"B" * 50, 0x0A3)],
        )
        modified_200 = bytes([200 ^ 0xFF]) + (bytes(range(1, 256)) * 2)[:299]
        self.new = build_archive(
            self.root / "new.bin",
            [(100, OLD_100, 0x0A1), (200, modified_200, 0x0A2), (300, NEW_300, 0x0A3), (400, NEW_400, 0x0B1)],
        )
        self.old_dir = split_blocks(self.old, self.root / "p_o")
        self.new_dir = split_blocks(self.new, self.root / "p_n")
        self.modified_200 = modified_200

    def tearDown(self):
        self.temp.cleanup()

    def test_plan_classifies_actions(self):
        plan, resources = plan_and_collect(
            Archive(self.old), BlockSet(self.new_dir), BlockSet(self.old_dir), collect=True
        )
        stats = plan["stats"]
        self.assertEqual(stats["changed"], 2)
        self.assertEqual(stats["in_place"], 1)
        self.assertEqual(stats["append"], 1)
        self.assertEqual(stats["skip-no-target"], 1)
        self.assertEqual(stats["unchanged"], 1)
        self.assertIsNotNone(resources)
        self.assertEqual(resources[200], self.modified_200)
        self.assertEqual(resources[300], NEW_300)

    def test_build_writes_and_verifies(self):
        output = self.root / "out.bin"
        plan_path = self.root / "plan.json"
        report = build(self.old, self.new_dir, self.old_dir, output, plan_path=plan_path)
        written = Archive(output)
        self.assertEqual(written.resource(200), self.modified_200)
        self.assertEqual(written.resource(300), NEW_300)
        self.assertEqual(written.resource(100), OLD_100)
        self.assertEqual(written.entry(300).offset % 16, 0)
        self.assertGreater(output.stat().st_size, self.old.stat().st_size)
        self.assertEqual(report["verify"]["verified"], 2)
        self.assertEqual(report["verify"]["untouched_checked"], 1)
        saved = json.loads(plan_path.read_text(encoding="utf-8"))
        self.assertEqual(saved["stats"]["changed"], 2)
        self.assertEqual(saved["xbox"]["sha256"], sha256_file(self.old))


if __name__ == "__main__":
    unittest.main()
