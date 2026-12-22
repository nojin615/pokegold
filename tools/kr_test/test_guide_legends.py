"""Check the guide's fixed-legend levels against both version branches."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import kr_guide
import kr_guide_data


class LegendLevelTest(unittest.TestCase):
    def test_levels_in_scripts(self):
        entries = kr_guide_data.legends(ROOT, kr_guide.LEGEND_ORDER)
        expected = {
            "GOLD": (50, 50, 50, 70, 30, 30, 40, 70),
            "SILVER": (50, 50, 50, 70, 30, 30, 70, 40),
        }
        for version, levels in expected.items():
            with self.subTest(version=version):
                actual = kr_guide_data.legend_levels(ROOT, entries, version)
                self.assertEqual(tuple(actual[species] for species in kr_guide.LEGEND_ORDER), levels)


if __name__ == "__main__":
    unittest.main()
