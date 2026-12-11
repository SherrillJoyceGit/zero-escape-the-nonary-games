import unittest

from tools.ze.sir import TextPatchError, find_talk, find_text, iter_talk, replace_text, replace_talk_text

SIR1 = (
    b"SIR1\x00\x00\x00\x00"
    b"Abad_010_020_03_00\x00Talk\x00\x8e\x9a\x00\x82\xc7\x82\xa4\x00"
    b"Abad_010_030_03_00\x00Talk\x00\x8e\x9a\x00abc\x00"
    b"A01b_010_010_01_00\x00Narration\x00\x00A loud noise.\x00"
    b"trailer"
)


class SirTests(unittest.TestCase):
    def test_iter_and_find(self):
        records = list(iter_talk(SIR1))
        self.assertEqual(len(records), 2)
        self.assertEqual(records[0].message_id, b"Abad_010_020_03_00")
        self.assertEqual(find_talk(SIR1, "Abad_010_030_03_00").text, b"abc")

    def test_equal_length_replace(self):
        updated = replace_talk_text(SIR1, "Abad_010_030_03_00", b"xyz")
        self.assertEqual(find_talk(updated, "Abad_010_030_03_00").text, b"xyz")
        self.assertIn(b"trailer", updated)
        self.assertEqual(len(updated), len(SIR1))

    def test_length_mismatch_is_rejected(self):
        with self.assertRaises(TextPatchError):
            replace_talk_text(SIR1, "Abad_010_030_03_00", b"toolong")

    def test_missing_message_is_rejected(self):
        with self.assertRaises(TextPatchError):
            find_talk(SIR1, "Nope_000_000_00_00")

    def test_narration_replace(self):
        self.assertEqual(find_text(SIR1, "narration", "A01b_010_010_01_00"), b"A loud noise.")
        updated = replace_text(SIR1, "narration", "A01b_010_010_01_00", b"TEST         ")
        self.assertEqual(find_text(updated, "narration", "A01b_010_010_01_00"), b"TEST         ")
        self.assertEqual(len(updated), len(SIR1))

    def test_nul_is_rejected(self):
        with self.assertRaises(TextPatchError):
            replace_talk_text(SIR1, "Abad_010_030_03_00", b"a\x00c")


if __name__ == "__main__":
    unittest.main()
