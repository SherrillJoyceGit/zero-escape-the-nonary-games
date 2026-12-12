import json
import tempfile
import unittest
from pathlib import Path

from tools.ze.names import NamePatchError, load_mapping, replace_names

TABLE = b"\x00".join(
    [
        b"SIR1\x00\x00\x00\x00",
        b"A01",
        "^赤文字のメモ用紙".encode("cp932"),
        "印着".encode("cp932"),
        "赤文字のメモ用紙".encode("cp932"),
        "^ドライバー".encode("cp932"),
        "精密ドライバー".encode("cp932"),
    ]
)


class NameTests(unittest.TestCase):
    def test_replace_with_padding_keeps_length(self):
        mapping = {"赤文字のメモ用紙": "紅字便箋", "ドライバー": "螺絲刀"}
        result = replace_names(TABLE, mapping)
        self.assertEqual(len(result), len(TABLE))
        self.assertIn("^紅字便箋".encode("cp932"), result)
        self.assertIn(b"^" + "螺絲刀".encode("cp932"), result)
        # 精密ドライバー 是另一个整段，不应被部分替换
        self.assertIn("精密ドライバー".encode("cp932"), result)

    def test_missing_name_is_rejected(self):
        with self.assertRaises(NamePatchError):
            replace_names(TABLE, {"存在しない": "不存在"})

    def test_too_long_name_is_rejected(self):
        with self.assertRaises(NamePatchError):
            replace_names(TABLE, {"ドライバー": "非常非常长的译名"})

    def test_load_mapping(self):
        with tempfile.TemporaryDirectory() as name:
            path = Path(name) / "map.json"
            path.write_text(json.dumps({"赤文字のメモ用紙": "紅字便箋"}, ensure_ascii=False), encoding="utf-8")
            mapping = load_mapping(path)
            self.assertEqual(mapping["赤文字のメモ用紙"], "紅字便箋")


if __name__ == "__main__":
    unittest.main()
