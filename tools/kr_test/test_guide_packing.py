"""Guide lists: bank packing (shared lines, bank limits) and the scrolling model (last line visible, repeated headings)."""
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from kr_guide import GuideList, pack_guide_lists


class PackingTest(unittest.TestCase):
    def test_equal_lines_and_candidates_are_stored_once(self):
        page = GuideList(b"t", [("head", b"h"), ("mon", b"m", 1, (1, 2)), ("mon", b"n", 2, (1, 2))])
        packed, banks = pack_guide_lists([("A", page), ("B", page)], [0x70])
        self.assertEqual(banks, [0x70])
        refs = re.findall(r"\tdw (KRLine\d+_\d+(?:, KRLine\d+_\d+)+)", packed)
        self.assertEqual(len(refs), 2)
        self.assertEqual(refs[0], refs[1])
        self.assertEqual(len(re.findall(r"^KRCand.*:$", packed, re.M)), 1)
        self.assertEqual(len(re.findall(r"^KRLine.*:$", packed, re.M)), 4)

    def big(self, first, count):
        return GuideList(b"t", [("text", bytes([0x80 + first, 0x80 + k // 100, 0x80 + k % 100]) + b"\x80" * 17) for k in range(count)])

    def test_next_bank_and_no_more_banks(self):
        blocks = [(f"L{k}", self.big(k, 250)) for k in range(4)]       # about 5750 bytes each
        packed, banks = pack_guide_lists(blocks, [0x70, 0x71])
        self.assertEqual(banks, [0x70, 0x71])
        with self.assertRaises(AssertionError):
            pack_guide_lists(blocks, [0x70])

    def test_a_line_wider_than_the_screen_stops_the_build(self):
        for line in (("text", b"\x80" * 21), ("mon", b"\x80" * 15, 1, (1,)), ("legend", b"\x80" * 17, 0, 0, 1)):
            with self.assertRaises(AssertionError):
                GuideList(b"t", [line])


class ScrollTest(unittest.TestCase):
    def test_last_line_and_repeated_heading(self):
        for mons in range(1, 12):
            lines = [("head", b"a"), ("note", b"b")] + [("mon", b"m", 1, (1,))] * mons
            page = GuideList(b"t", lines, repeat=True)
            for top in range(page.positions):
                want = [] if top == 0 else [0] if top == 1 else [0, 1]
                self.assertEqual(page.repeated(top), want)
            self.assertIn(len(lines) - 1, page.screen(page.positions - 1))
            if page.positions > 1:
                self.assertNotIn(len(lines) - 1, page.screen(page.positions - 2))


if __name__ == "__main__":
    unittest.main()
