"""Eggs hatch within 50 steps of being received (user decision 2026-12-22, kr_patch.patch_egg_hatch) — headless mGBA.

Usage: python -X utf8 tools/kr_test/hatch.py --rom .build/hatch/gold.gbc --name gold [--save <.sav>] [--expect old]
- five: the ending save (REA_repo tests/saves/<name>/ending.sav), five eggs with 10/40/10/25/120 cycles left behind the lead mon
- gift: the same save, moved to the Violet City Pokémon Center with the event flags of that point (aide there, egg not given):
  talk to Elm's aide, say yes, receive the Togepi egg, walk until it hatches
- pass: every egg hatches by step 50, species as set, level 5, friendship 220, HP not 0, and the party is the same after
  saving from the START menu, resetting and continuing
- --expect old: on the ROM before the change the five eggs must not all hatch within 50 steps
- screens and logs: .build/hatch/run/
"""
import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import kr_guide_data as D  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
W = REPO / ".build/hatch/run"
EGGS = [(175, 10), (147, 40), (173, 10), (174, 25), (143, 120)]
FLAGS = ["EVENT_ELMS_AIDE_IN_VIOLET_POKEMON_CENTER", "EVENT_GOT_TOGEPI_EGG_FROM_ELMS_AIDE", "EVENT_REFUSED_TO_TAKE_EGG_FROM_ELMS_AIDE",
         "EVENT_TOGEPI_HATCHED"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rom", required=True)
    ap.add_argument("--name", required=True, choices=["gold", "silver"])
    ap.add_argument("--save")
    ap.add_argument("--expect", choices=["new", "old"], default="new")
    a = ap.parse_args()
    W.mkdir(parents=True, exist_ok=True)
    save = Path(a.save or REPO.parent / f"REA_repo/tests/saves/{a.name}/ending.sav")
    flags = D.consts(REPO, FLAGS)
    rom = f"{a.name}_{a.expect}.gbc"
    shutil.copyfile(a.rom, W / rom)
    bad = 0
    for mode in ("five", "gift"):
        n = f"{a.name}_{a.expect}_{mode}"
        shutil.copyfile(save, W / f"{n}.sav")
        lua = Path(__file__).with_name("hatch.lua").read_text(encoding="utf-8")
        for k, v in {"--MODE--": mode, "--NAME--": n, "--EGGS--": ", ".join(f"{{{s}, {c}}}" for s, c in EGGS),
                     "--CLEAR--": ", ".join(str(flags[f]) for f in FLAGS)}.items():
            lua = lua.replace(k, v)
        (W / f"{n}.lua").write_text(lua, encoding="utf-8")
        log = W / f"{n}.txt"
        log.unlink(missing_ok=True)
        subprocess.run(["docker", "run", "--rm", "--network", "none", "-m", "1000m", "-v", f"{W.as_posix()}:/work", "mgba-headless", f"/work/{rom}", f"/work/{n}.lua", "900"],
                       stdin=subprocess.DEVNULL, capture_output=True, env=dict(os.environ, MSYS_NO_PATHCONV="1"))
        got, party, gift = {}, {}, None
        for line in log.read_text().splitlines():
            f = line.split()
            if f[0] == "egg":
                got[int(f[1])] = int(f[2])
            elif f[0] == "gift":
                gift = [int(x) for x in f[1:]]
            elif len(f) > 1:
                party[f[0]] = [[int(v) for v in x.split(",")] for x in f[1:]]   # list species, species, friendship, level, max HP
        start, end = party.get("start", []), party.get("hatched", [])
        eggs = [i for i, m in enumerate(start) if m[0] == 0xFD]
        want = [s for s, _ in EGGS] if mode == "five" else [175]
        steps = [got.get(i) for i in eggs]
        fast = len(eggs) == len(want) and None not in steps and max(steps) <= 50
        if a.expect == "old":
            ok = not fast if mode == "five" else gift is not None and gift[1] == gift[0] + 1
            bad += not ok
            print("PASS" if ok else "FAIL", n, "steps", steps, "gift", gift)
            continue
        born = [end[i] for i in eggs] if len(end) == len(start) else []
        same = [m[1] for m in born] == want and all(m[0] == m[1] and m[2] >= 220 and m[3] == 5 and m[4] for m in born)
        again = bool(end) and end == party.get("again")
        ok = fast and same and again and (mode == "five" or gift == [len(start) - 1, len(start)])
        bad += not ok
        print("PASS" if ok else "FAIL", n, "steps", steps, "born", born, "save+continue", again, "gift", gift)
    print(a.name, "FAIL" if bad else "PASS")
    sys.exit(bool(bad))


if __name__ == "__main__":
    main()
