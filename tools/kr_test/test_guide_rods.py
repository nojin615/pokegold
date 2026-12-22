"""Checks that fishing methods retain separate headings and full candidate sets."""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import kr_guide


class FishingSectionsTest(unittest.TestCase):
    def sections(self, rods):
        facts = SimpleNamespace(species=["A", "B", "C"], grass_lv=[],
                                water_lv=[(1, 1, [(5, 1)])], fishgroup_of={(1, 1): 1})
        return kr_guide.wild_sections(facts, 1, 1, "ROUTE", {1: rods}, {})[1:]

    def test_common_to_three_only_is_trimmed(self):
        sections = self.sections([
            [("A", 5)],
            [("A", 5), ("B", 8)],
            [("A", 5), ("B", 9), ("C", 10)],
        ])
        self.assertEqual([label for label, _ in sections],
                         ["낡은낚싯대", "좋은낚싯대", "대단한낚싯대"])
        self.assertEqual([[row[0] for row in rows] for _, rows in sections], [[1], [2], [2, 3]])
        self.assertEqual(sections[1][1][0][3], (1, 2))
        self.assertEqual(sections[2][1][0][3], (1, 2, 3))

    def test_empty_after_trimming_keeps_each_heading(self):
        sections = self.sections([[("A", 5)]] * 3)
        self.assertEqual(len(sections), 3)
        self.assertEqual([len(rows) for _, rows in sections], [1, 0, 0])

    def test_acquisition_lines_have_colon_and_location(self):
        for method, (_, location) in kr_guide.METHOD_PLACE.items():
            with self.subTest(method=method):
                self.assertEqual(kr_guide.method_note(method if method == "파도타기" else method + "낚싯대 밤", lambda text: text),
                                 ["받는 곳: " + location])


if __name__ == "__main__":
    unittest.main()
