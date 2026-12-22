"""Check the two-version guide build command without running Docker."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import kr_guide


class GuideBuildTest(unittest.TestCase):
    def test_outputs_are_separate_from_distribution(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            with patch.object(kr_guide, "HERE", repo / "tools"), patch.object(sys, "argv", ["kr_guide.py"]), \
                    patch.object(kr_guide.subprocess, "run") as run:
                kr_guide.main()
            self.assertEqual(run.call_count, 2)
            for call, version, source in zip(run.call_args_list, ("gold", "silver"),
                                               ("baserom_kr.gbc", "baserom_kr_silver.gbc")):
                cmd = call.args[0]
                self.assertEqual(Path(cmd[cmd.index("--base") + 1]), repo / ".build" / "kr" / source)
                self.assertEqual(Path(cmd[cmd.index("--out") + 1]), repo / ".build" / "guide3" / f"{version}.gbc")
                self.assertTrue(call.kwargs["check"])

    def test_font_restore_call_chain_is_checked(self):
        rom = bytearray(256)
        rom[3:6] = bytes((0xCD, 0x20, 0))
        rom[0x20 + 12:0x20 + 18] = bytes((0xCD, 0x50, 0, 0xCD, 0x60, 0))
        for addr in (0x50, 0x60):
            rom[addr:addr + 7] = bytes((0x3E, 0x3E, 0x21, 0, 0x40, 0xCF, 0xC9))
        kr_guide.check_font_reload(rom, 0)
        rom[0x60] = 0
        with self.assertRaises(AssertionError):
            kr_guide.check_font_reload(rom, 0)


if __name__ == "__main__":
    unittest.main()
