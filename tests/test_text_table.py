import json
import tempfile
import unittest
from pathlib import Path

from tools.ze.text_table import TextTableError, load_text_map, replace_strings

TABLE = b"\x00".join(
    [
        b"SIR1",
        "アイテムはアイコンをクリック".encode("cp932"),
        "で簡単に切り替えることができます。".encode("cp932"),
        "突如窓ガラスが砕け散り、大量の水が流れ込んできたのだ。".encode("cp932"),
    ]
)


class TextTableTests(unittest.TestCase):
    def test_replace_keeps_length_and_control_codes(self):
        mapping = {
            "アイテムはアイコンをクリック": "点撃図標或按",
            "で簡単に切り替えることができます。": "即可簡単切替物品。",
            "突如窓ガラスが砕け散り、大量の水が流れ込んできたのだ。": "突然窓玻璃碎裂，大量水流入。",
        }
        result = replace_strings(TABLE, mapping)
        self.assertEqual(len(result), len(TABLE))
        self.assertIn("点撃図標或按".encode("cp932"), result)
        self.assertIn("突然窓玻璃碎裂，大量水流入。".encode("cp932"), result)

    def test_missing_source_is_rejected(self):
        with self.assertRaises(TextTableError):
            replace_strings(TABLE, {"存在しない": "不存在"})

    def test_too_long_is_rejected(self):
        with self.assertRaises(TextTableError):
            replace_strings(TABLE, {"アイテムはアイコンをクリック": "非常非常非常长的译名"})

    def test_load_text_map(self):
        with tempfile.TemporaryDirectory() as name:
            path = Path(name) / "map.json"
            path.write_text(json.dumps({"4579": {"脱出パート": "脱出部分"}}, ensure_ascii=False), encoding="utf-8")
            mapping = load_text_map(path)
            self.assertEqual(mapping[4579]["脱出パート"], "脱出部分")


if __name__ == "__main__":
    unittest.main()
