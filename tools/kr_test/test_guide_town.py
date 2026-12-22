"""Check the ordering and deduplication of town guide rows."""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import kr_guide


class TownRowsTest(unittest.TestCase):
    def test_required_items_come_before_people(self):
        enc = lambda text: bytes(0x80 + ord(c) % 100 for c in text)
        person = {"kind": "mart", "a": None, "b": None, "map": "Town", "where": "집"}
        facts = SimpleNamespace(species=[], d=b"", C={}, keys=[(None, "도구", "Town", "센터")],
                                towns=[person, person], maps={"Town": (1, 1, "LM", "F")},
                                landmark_of={(1, 1): 1})
        with patch.object(kr_guide, "item_names", return_value={}):
            rows = kr_guide.town_rows(facts, {}, enc, {})[1]
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0], ("head", enc("필수: 도구"), enc("  센터")))
        self.assertEqual(rows[1], ("text", enc("상점"), enc("  집")))


if __name__ == "__main__":
    unittest.main()
