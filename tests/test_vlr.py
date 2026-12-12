import json
import tempfile
import unittest
from pathlib import Path

from tests.vlr_synthetic import (
    archive_with,
    blocksets,
    dds,
    fot_font,
    lua_chunk,
    skp2_font,
    zip_bytes,
)
from tools.ze.archive import Archive
from tools.ze.steam_patch import BlockSet
from tools.ze.vlr import (
    build_vlr,
    font_gate,
    lua_body,
    merge_zip,
    parse_zip_local,
    plan_vlr,
    text_coverage,
)


class LuaTests(unittest.TestCase):
    def test_body_ignores_source_path(self):
        first = lua_chunk(b"@old/path.lua\x00", [b"hello\x00"])
        second = lua_chunk(b"@new.lua\x00", [b"hello\x00"])
        self.assertEqual(lua_body(first), lua_body(second))

    def test_body_detects_string_change(self):
        first = lua_chunk(b"@x.lua\x00", [b"hello\x00"])
        second = lua_chunk(b"@x.lua\x00", [b"world\x00"])
        self.assertNotEqual(lua_body(first), lua_body(second))


class FontTests(unittest.TestCase):
    def test_fot_build_id_is_allowed(self):
        old = fot_font([0x41, 0x4E00], tail=b"\x00" * 16)
        xbox = fot_font([0x41, 0x4E00], tail=b"\x00" * 7 + b"\x01" + b"\x00" * 8)
        new = fot_font([0x41, 0x4E00, 0x4E01], tail=b"\x00" * 16)
        safe, reason = font_gate(old, xbox, new)
        self.assertTrue(safe, reason)

    def test_fot_cmap_change_is_rejected(self):
        old = fot_font([0x41, 0x4E00])
        xbox = fot_font([0x41, 0x4E01])
        new = fot_font([0x41, 0x4E02])
        safe, _reason = font_gate(old, xbox, new)
        self.assertFalse(safe)

    def test_skp2_to_fot_is_allowed(self):
        old = skp2_font()
        xbox = skp2_font(tail=b"\x00" * 7 + b"\x01" + b"\x00" * 8)
        new = fot_font([0x41])
        safe, reason = font_gate(old, xbox, new)
        self.assertTrue(safe, reason)


class ZipTests(unittest.TestCase):
    def test_merge_keeps_xbox_platform_entries(self):
        old = zip_bytes({"a.dds": b"old-a", "b.dds": b"old-b", "c.dds": b"same"})
        xbox = zip_bytes({"a.dds": b"xbox-a", "b.dds": b"old-b", "c.dds": b"same"})
        new = zip_bytes({"a.dds": b"new-a", "b.dds": b"old-b", "c.dds": b"same"})
        merged = merge_zip(old, xbox, new)
        self.assertIsNotNone(merged)
        rebuilt, stats = merged
        self.assertEqual(stats["replaced"], 1)
        self.assertEqual(stats["kept"], 2)
        entries = {entry.name: entry.plain() for entry in parse_zip_local(rebuilt)}
        self.assertEqual(entries["a.dds"], b"new-a")
        self.assertEqual(entries["b.dds"], b"old-b")
        self.assertEqual(entries["c.dds"], b"same")


class PlanTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.lua_old = lua_chunk(b"@old.lua\x00", [b"hello\x00"])
        self.lua_xbox = lua_chunk(b"@xbox.lua\x00", [b"hello\x00"])
        self.lua_new = lua_chunk(b"@new.lua\x00", [b"\xe4\xbd\xa0\x00"])
        self.font_old = fot_font([0x41, 0x4E00], tail=b"\x00" * 16)
        self.font_xbox = fot_font([0x41, 0x4E00], tail=b"\x00" * 16)
        self.font_new = fot_font([0x41, 0x4F60, 0x4E61], tail=b"\x00" * 16)
        self.zip_old = zip_bytes({"a.dds": b"old-a", "b.dds": b"old-b"})
        self.zip_xbox = zip_bytes({"a.dds": b"xbox-a", "b.dds": b"old-b"})
        self.zip_new = zip_bytes({"a.dds": b"new-a", "b.dds": b"old-b"})
        self.dds_old = dds(b"old")
        self.dds_xbox = dds(b"old")
        self.dds_new = dds(b"new")
        self.platform_old = dds(b"same")
        self.platform_xbox = dds(b"xbox")
        self.platform_new = dds(b"same")
        self.drift_old = lua_chunk(b"@drift.lua\x00", [b"old\x00"])
        self.drift_xbox = lua_chunk(b"@drift.lua\x00", [b"xbox\x00"])
        self.drift_new = lua_chunk(b"@drift.lua\x00", [b"new\x00"])
        self.no_target = dds(b"no-target")

        xbox_resources = [
            (1, self.lua_xbox, 0x101),
            (2, self.font_xbox, 0x102),
            (3, self.zip_xbox, 0x103),
            (4, self.dds_xbox, 0x104),
            (6, self.platform_xbox, 0x106),
            (7, self.drift_xbox, 0x107),
            (9, dds(b"amb-a"), 0x109),
            (10, dds(b"amb-b"), 0x109),
        ]
        old_resources = [
            (1, self.lua_old, 0x101),
            (2, self.font_old, 0x102),
            (3, self.zip_old, 0x103),
            (4, self.dds_old, 0x104),
            (6, self.platform_old, 0x106),
            (7, self.drift_old, 0x107),
            (8, self.no_target, 0x108),
            (9, dds(b"amb-old"), 0x109),
        ]
        new_resources = [
            (1, self.lua_new, 0x101),
            (2, self.font_new, 0x102),
            (3, self.zip_new, 0x103),
            (4, self.dds_new, 0x104),
            (6, self.platform_new, 0x106),
            (7, self.drift_new, 0x107),
            (8, self.no_target, 0x108),
            (9, dds(b"amb-new"), 0x109),
        ]
        self.xbox_path = archive_with(self.root / "xbox.bin", xbox_resources)
        old_path = archive_with(self.root / "old.bin", old_resources)
        new_path = archive_with(self.root / "new.bin", new_resources)
        self.old_dir, self.new_dir = blocksets(self.root, old_path, new_path)

    def tearDown(self):
        self.temp.cleanup()

    def test_plan_classifies(self):
        plan, resources = plan_vlr(
            Archive(self.xbox_path), BlockSet(self.new_dir), BlockSet(self.old_dir), collect=True
        )
        stats = plan["stats"]
        self.assertEqual(stats["changed"], 4)
        self.assertEqual(stats["in_place"], 1)
        self.assertEqual(stats["append"], 3)
        self.assertEqual(stats["skip-platform-diff"], 1)
        self.assertEqual(stats["skip-uncertain"], 1)
        self.assertEqual(stats["skip-no-target"], 1)
        self.assertEqual(stats["skip-ambiguous"], 1)
        self.assertIsNotNone(resources)
        self.assertEqual(resources[1], self.lua_new)
        self.assertEqual(resources[2], self.font_new)
        self.assertEqual(resources[4], self.dds_new)

    def test_build_and_verify(self):
        output = self.root / "out.bin"
        plan_path = self.root / "plan.json"
        report = build_vlr(
            self.xbox_path,
            self.new_dir,
            self.old_dir,
            output,
            plan_path=plan_path,
            full_verify=True,
        )
        written = Archive(output)
        self.assertEqual(written.resource(1), self.lua_new)
        self.assertEqual(written.resource(2), self.font_new)
        self.assertEqual(written.resource(4), self.dds_new)
        self.assertEqual(report["verify"]["verified"], 4)
        saved = json.loads(plan_path.read_text(encoding="utf-8"))
        self.assertEqual(saved["stats"]["changed"], 4)
        self.assertEqual(saved["kinds"]["lua"], 2)

        merged = {entry.name: entry.plain() for entry in parse_zip_local(written.resource(3))}
        self.assertEqual(merged["a.dds"], b"new-a")
        self.assertEqual(merged["b.dds"], b"old-b")

    def test_text_coverage(self):
        coverage = text_coverage(BlockSet(self.new_dir), [0])
        self.assertEqual(coverage["lua_resources"], 1)
        self.assertEqual(coverage["missing_cjk"], 0)


if __name__ == "__main__":
    unittest.main()
